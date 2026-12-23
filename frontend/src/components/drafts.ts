/**
 * Form-shaped versions of the API types.
 *
 * These live apart from the components that render them so those files export
 * components only, which is what Vite's fast refresh needs to work properly.
 */

import { findByName } from '../api/lookups'
import type { ImageUpload, Lookup, RecipeDraft, RecipeIngredientCreate } from '../api/types'
import type { Denominator } from './amount'

/** The scalar half of a recipe — everything `RecipeUpdate` accepts. */
export interface RecipeScalars {
  name: string
  cookbook_id: number | null
  cookbook_page: number | null
  /** Only without a cookbook; a cookbook recipe's author is its cookbook's. */
  author_id: number | null
  active_cook_time: number | null
  inactive_cook_time: number | null
  servings: number | null
  notes: string | null
  source_url: string | null
  /** Sorted, so the edit form's dirty check ignores the order tags were picked in. */
  tag_ids: number[]
}

export const emptyScalars: RecipeScalars = {
  name: '',
  cookbook_id: null,
  cookbook_page: null,
  author_id: null,
  active_cook_time: null,
  inactive_cook_time: null,
  servings: null,
  notes: null,
  source_url: null,
  tag_ids: [],
}

/**
 * One ingredient row, mid-edit. Ids are null until something is picked;
 * preparation may stay null. The amount is an improper fraction: "3 ½" is 7/2.
 */
export interface IngredientDraft {
  ingredient_id: number | null
  measurement_id: number | null
  preparation_id: number | null
  amount_numerator: number
  amount_denominator: Denominator
  /** As typed; toLine trims them, and blank is none. */
  group: string | null
  note: string | null
  /** Imported names that match no existing row, by field; the row is created when the recipe is saved. */
  pending?: Partial<Record<LookupKind, string>>
  /** Each pending name as imported, kept after a pick replaces it, for the "Always match" box. */
  imported?: Partial<Record<LookupKind, string>>
  /** The ticked "Always match" boxes: save the imported name as an alias of the picked row. A new pick unticks. */
  remember?: Partial<Record<LookupKind, boolean>>
  /** What `remember` saves, filled in on save. */
  aliases?: Partial<Record<LookupKind, string>>
}

export type LookupKind = 'ingredient' | 'measurement' | 'preparation'

export const emptyIngredient: IngredientDraft = {
  ingredient_id: null,
  measurement_id: null,
  preparation_id: null,
  amount_numerator: 1,
  amount_denominator: 1,
  group: null,
  note: null,
}

/** A row's group and note as the API takes them: trimmed, and null when blank (a blank string is a 422). */
export function toLine<T extends IngredientDraft>(draft: T): T {
  return { ...draft, group: draft.group?.trim() || null, note: draft.note?.trim() || null }
}

/** The groups already used by these rows, for the Group field's suggestions. */
export const groupsOf = (rows: readonly { group: string | null }[]) => [
  ...new Set(rows.flatMap((row) => (row.group?.trim() ? [row.group.trim()] : []))),
]

/** Submittable once an ingredient and measurement are picked and the amount is above zero. */
export function isComplete(draft: IngredientDraft): draft is IngredientDraft & RecipeIngredientCreate {
  return (
    draft.ingredient_id !== null &&
    draft.measurement_id !== null &&
    Number.isInteger(draft.amount_numerator) &&
    draft.amount_numerator >= 1
  )
}

/** Like isComplete, but a pending (to-be-created) ingredient or measurement counts as picked. */
export function isFilled(draft: IngredientDraft): boolean {
  const picked = (id: number | null, pending: string | undefined) => id !== null || Boolean(pending)
  return (
    picked(draft.ingredient_id, draft.pending?.ingredient) &&
    picked(draft.measurement_id, draft.pending?.measurement) &&
    Number.isInteger(draft.amount_numerator) &&
    draft.amount_numerator >= 1
  )
}

/** What CreateRecipeForm starts from. */
export interface RecipeInitial {
  scalars: RecipeScalars
  ingredients: IngredientDraft[]
  requirements: string[]
  steps: string[]
  image?: ImageUpload | null
  /** An imported author's name that matches no author; added when the recipe is saved without a cookbook. */
  pendingAuthor?: string
}

/** Trimmed, lower-cased and without accents, for searches that ignore both. */
export const fold = (text: string) => text.trim().toLowerCase().normalize('NFKD').replace(/\p{M}/gu, '')

/**
 * The name trimmed, lower-cased and without accents, hyphens as spaces, and its last word in the singular by the
 * common English endings: "Onions" gives "onion", "All-Purpose Flour" "all purpose flour", "jalapeños" "jalapeno",
 * "berries" "berry". Not a dictionary: it only has to make a plural and its singular meet, and a word that ends in
 * "ss" ("glass") is left alone. The backend's `name_key` (app/services/matching.py) is the same; both run the cases in
 * src/test/name-matching.json.
 */
export function nameKey(name: string): string {
  const word = fold(name).replaceAll('-', ' ')
  if (word.endsWith('ies') && word.length > 4) return `${word.slice(0, -3)}y`
  if (/(ch|sh|x|z|ss|o)es$/.test(word)) return word.slice(0, -2)
  if (word.endsWith('s') && !word.endsWith('ss') && word.length > 3) return word.slice(0, -1)
  return word
}

/** An existing row of the same name: by case, else the oldest (lowest id) with the same nameKey, else one with an alias of that key. */
export function matchName<T extends Lookup>(items: readonly T[], name: string): T | undefined {
  const key = nameKey(name)
  return (
    findByName(items, name) ??
    items.filter((item) => nameKey(item.name) === key).reduce<T | undefined>((oldest, item) => (oldest && oldest.id < item.id ? oldest : item), undefined) ??
    matchAlias(items, name)?.item
  )
}

/** The row with an alias that matches `name`, and that alias. The server keeps alias keys unique within a kind. */
export function matchAlias<T extends Lookup>(items: readonly T[], name: string): { item: T; alias: string } | undefined {
  const key = nameKey(name)
  for (const item of items) {
    const alias = item.aliases?.find((alias) => nameKey(alias.name) === key)
    if (alias) return { item, alias: alias.name }
  }
}

/** No alias may have fewer than two letters: matching ignores case, so "t" would also catch "T". */
export const canBeAlias = (name: string) => (nameKey(name).match(/\p{L}/gu)?.length ?? 0) >= 2

/** An imported draft as form state: the server's matched ids applied, each unmatched name left pending, and no tags. */
export function fromImport(draft: RecipeDraft, sourceUrl: string | null = null): RecipeInitial {
  // The schema only says these are integers, but the API 422s below its minimums (servings 1, times 0); leave it blank instead.
  const atLeast = (min: number, value: number | null) => (value !== null && value >= min ? value : null)
  // Normalized like the backend's fetch, since saving rejects "HTTPS:", spaces and more than SourceUrl's 2048 characters.
  const href = sourceUrl === null ? null : URL.parse(sourceUrl)?.href
  const author = draft.author?.trim()
  return {
    pendingAuthor: author && draft.author_id === null ? author : undefined,
    scalars: {
      ...emptyScalars,
      author_id: draft.author_id,
      name: draft.name,
      servings: atLeast(1, draft.servings),
      active_cook_time: atLeast(0, draft.active_cook_time),
      inactive_cook_time: atLeast(0, draft.inactive_cook_time),
      notes: draft.notes?.trim() || null,
      source_url: href && href.length <= 2048 ? href : null,
    },
    ingredients: draft.ingredients.map((line) => {
      const pending: Partial<Record<LookupKind, string>> = {}
      const apply = (kind: LookupKind, id: number | null, name: string | null) => {
        if (id === null && name?.trim()) pending[kind] = name.trim()
        return id
      }
      return {
        ingredient_id: apply('ingredient', line.ingredient_id, line.ingredient),
        measurement_id: apply('measurement', line.measurement_id, line.measurement),
        preparation_id: apply('preparation', line.preparation_id, line.preparation),
        amount_numerator: line.amount_numerator,
        amount_denominator: line.amount_denominator,
        group: line.group,
        note: line.note,
        pending,
        imported: { ...pending },
      }
    }),
    requirements: draft.requirements,
    steps: draft.steps,
  }
}

/** A copy of `items` with the one at `index` moved one place up (-1) or down (+1). */
export function moveItem<T>(items: T[], index: number, delta: -1 | 1): T[] {
  const target = index + delta
  if (target < 0 || target >= items.length) return items
  const moved = [...items]
  ;[moved[index], moved[target]] = [moved[target], moved[index]]
  return moved
}
