/**
 * Hooks for the standalone resources: ingredients, measurements, preparations,
 * authors, tags, and cookbooks.
 *
 * Ingredients, measurements, preparations, authors, and tags all have the same shape
 * — an id and a unique name, created from `{ name }` — so they share one hook
 * factory. Cookbooks are separate: they are created with an `author_id` but
 * read back with the whole author nested.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { ApiError, api } from './client'
import type { Author, Cookbook, CookbookCreate, CookbookUpdate, ImageUpload, Ingredient, Lookup, LookupWithUse, Measurement, Preparation, Tag } from './types'

/**
 * `name` is unique on all of these tables, and POSTing a duplicate returns 409.
 * Callers check the cached list before creating to skip that round trip;
 * `findByName` below is how the pickers do it.
 */
export function findByName<T extends Lookup>(items: readonly T[] | undefined, name: string): T | undefined {
  const needle = name.trim().toLowerCase()
  return oldest(items?.filter((item) => item.name.trim().toLowerCase() === needle))
}

/** The row with the lowest id: lists come sorted by name, and the server picks the oldest of several matches. */
export function oldest<T extends Lookup>(items: readonly T[] | undefined): T | undefined {
  return items?.reduce<T | undefined>((first, item) => (first && first.id < item.id ? first : item), undefined)
}

/** Replaces the API's generic 409 detail with `message`; the original stays on `cause`. */
const explainConflict = (message: string) => (error: unknown) => {
  if (error instanceof ApiError && error.status === 409) throw new Error(message, { cause: error })
  throw error
}

/**
 * Explains the unique-name 409 a merge gets when the kept author already has a cookbook of the same name, the only
 * unique clash a merge can hit. Any other 409 (a row deleted elsewhere mid-merge) keeps the API's text.
 */
const mergeClash = (error: unknown) => {
  if (error instanceof ApiError && error.message === 'Already exists')
    throw new Error('Both have a cookbook with the same name. Rename one of them first.', { cause: error })
  throw error
}

/** `usedBy` names what holds a reference, for the 409 a delete of a row in use returns. */
function lookupHooks<T extends Lookup>(resource: string, usedBy: string) {
  const key = [resource] as const
  const path = `/${resource}/`

  return {
    useList: () => useQuery({ queryKey: key, queryFn: () => api.get<T[]>(path) }),

    useCreate: () => {
      const queryClient = useQueryClient()
      return useMutation({
        mutationFn: (name: string) => api.post<T>(path, { name }),
        // The refresh after every mutation (queryClient.ts) can fail without throwing, so seed
        // the list for the picker to show the row it selects. Only a loaded list: seeding an
        // unloaded one would pass off a one-row list as complete.
        onSuccess: (created) => queryClient.setQueryData<T[]>(key, (current) => current && [...current, created]),
      })
    },

    useUpdate: () =>
      useMutation({
        /** `keepOldName` makes the old name an alias, so imports of it keep finding the row. Not for tags. */
        mutationFn: ({ id, name, keepOldName }: { id: number; name: string; keepOldName?: boolean }) =>
          api.patch<T>(`${path}${id}`, { name, ...(keepOldName && { keep_old_name: true }) }).catch((error: unknown) => {
            // "Already exists" is the unique name; any other 409 is a clash with an alias or a similar name.
            const message =
              keepOldName && error instanceof ApiError && error.message !== 'Already exists'
                ? 'Another row already matches the old or the new name. Merge the two, or save without “Always match”.'
                : `Another one is already called “${name}”.`
            return explainConflict(message)(error)
          }),
      }),

    useDelete: () =>
      useMutation({
        mutationFn: (id: number) =>
          api.delete(`${path}${id}`).catch(explainConflict(`It’s still used by ${usedBy}, so it can’t be deleted.`)),
      }),

    /** Moves everything that uses `id` to `intoId`, then deletes `id`. */
    useMerge: () =>
      useMutation({
        mutationFn: ({ id, intoId }: { id: number; intoId: number }) =>
          api.post<T>(`${path}${id}/merge/${intoId}`, undefined).catch(mergeClash),
      }),

    /** Lets two rows marked "not the same" be suggested as duplicates again. */
    useDeleteNotDuplicate: () =>
      useMutation({
        mutationFn: ({ id, otherId }: { id: number; otherId: number }) => api.delete(`${path}${id}/not-duplicates/${otherId}`),
      }),

    /** Removes one of row `id`'s aliases; tags have none. Recipes keep the rows they use. */
    useDeleteAlias: () =>
      useMutation({
        mutationFn: ({ id, aliasId }: { id: number; aliasId: number }) => api.delete(`${path}${id}/aliases/${aliasId}`),
      }),
  }
}

export const ingredients = lookupHooks<Ingredient & LookupWithUse>('ingredients', 'a recipe')
export const measurements = lookupHooks<Measurement & LookupWithUse>('measurements', 'a recipe')
export const preparations = lookupHooks<Preparation & LookupWithUse>('preparations', 'a recipe')
export const authors = lookupHooks<Author & LookupWithUse>('authors', 'a cookbook')
// Deleting a tag removes it from its recipes, so its delete never conflicts.
export const tags = lookupHooks<Tag & LookupWithUse>('tags', 'a recipe')

export const useIngredients = ingredients.useList
export const useCreateIngredient = ingredients.useCreate
export const useMeasurements = measurements.useList
export const useCreateMeasurement = measurements.useCreate
export const usePreparations = preparations.useList
export const useCreatePreparation = preparations.useCreate
export const useAuthors = authors.useList
export const useCreateAuthor = authors.useCreate
export const useTags = tags.useList
export const useCreateTag = tags.useCreate

export function useCookbooks() {
  return useQuery({ queryKey: ['cookbooks'], queryFn: () => api.get<Cookbook[]>('/cookbooks/') })
}

/** Explains the unique-name 409; a 409 for a missing author (deleted elsewhere) keeps the API's text. */
const cookbookClash = (error: unknown) => {
  if (error instanceof ApiError && error.message === 'Already exists')
    throw new Error('That author already has a cookbook with this name.', { cause: error })
  throw error
}

export function useCreateCookbook() {
  return useMutation({
    mutationFn: (cookbook: CookbookCreate) => api.post<Cookbook>('/cookbooks/', cookbook).catch(cookbookClash),
  })
}

export function useUpdateCookbook() {
  return useMutation({
    mutationFn: ({ id, ...changes }: CookbookUpdate & { id: number }) =>
      api.patch<Cookbook>(`/cookbooks/${id}`, changes).catch(cookbookClash),
  })
}

/** The API unlinks the cookbook's recipes and clears their page numbers. */
export function useDeleteCookbook() {
  return useMutation({ mutationFn: (id: number) => api.delete(`/cookbooks/${id}`) })
}

export const useSetCookbookImage = (id: number) =>
  useMutation({ mutationFn: (image: ImageUpload) => api.put<Cookbook>(`/cookbooks/${id}/image`, image) })

export const useRemoveCookbookImage = (id: number) =>
  useMutation({ mutationFn: () => api.delete(`/cookbooks/${id}/image`) })
