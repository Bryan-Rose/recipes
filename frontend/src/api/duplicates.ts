/** Hooks for the Duplicates page: suggested groups of names, merging a group, and marking one "not the same". */
import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'

import { api } from './client'
import type { DuplicateGroup, DuplicateMerge, DuplicateMergeResult, LookupUse } from './types'

/** Authors aren't here: an import adds about one per book, which the Lookups page handles. */
export const DUPLICATE_KINDS = { ingredients: 'Ingredients', measurements: 'Measurements', preparations: 'Preparations' }
export type DuplicateKind = keyof typeof DUPLICATE_KINDS

/**
 * The suggestions, computed when the page opens, when the kind or cookbook changes, and by refetch(). Not after each
 * change: comparing every name takes a while, so `manual` keeps queryClient.ts from refetching it, and the mutations
 * below take what they settle off the list instead.
 */
export function useDuplicates(kind: DuplicateKind, cookbookId: number | null) {
  return useQuery({
    queryKey: ['duplicates', kind, cookbookId],
    queryFn: () => api.get<DuplicateGroup[]>(`/${kind}/duplicates${cookbookId === null ? '' : `?cookbook_id=${cookbookId}`}`),
    meta: { manual: true },
    refetchOnReconnect: false,
    // Coming back recomputes, so don't show the old list meanwhile.
    gcTime: 0,
  })
}

/** Up to three recipe lines that use the row. `manual`: the row may be the one a merge just removed. */
export function useLookupUses(kind: DuplicateKind, id: number) {
  return useQuery({ queryKey: ['uses', kind, id], queryFn: () => api.get<LookupUse[]>(`/${kind}/${id}/uses`), meta: { manual: true } })
}

function updateGroups(queryClient: QueryClient, kind: DuplicateKind, update: (groups: DuplicateGroup[]) => DuplicateGroup[]) {
  queryClient.setQueriesData<DuplicateGroup[]>({ queryKey: ['duplicates', kind] }, (groups) => groups && update(groups))
}

export const groupKey = (group: DuplicateGroup) => group.rows.map((row) => row.id).join('-')

/** Merges a group; it leaves the list with every other group that names a row the merge removed. */
export function useMergeDuplicates(kind: DuplicateKind) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ merge }: { group: DuplicateGroup; merge: DuplicateMerge }) =>
      api.post<DuplicateMergeResult>(`/${kind}/duplicates/merge`, merge),
    onSuccess: ({ kept, removed_ids }, { group }) =>
      updateGroups(queryClient, kind, (groups) =>
        groups
          .filter((other) => groupKey(other) !== groupKey(group) && !other.rows.some((row) => removed_ids.includes(row.id)))
          // The merge may have renamed it.
          .map((other) => ({ rows: other.rows.map((row) => (row.id === kept.id ? { ...row, name: kept.name } : row)) })),
      ),
  })
}

/** Marks every pair of the group's rows as not the same. Storing a pair twice is fine, so a failed one can be retried. */
export function useDismissDuplicates(kind: DuplicateKind) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: async ({ rows }: DuplicateGroup) => {
      for (const [index, row] of rows.entries())
        for (const other of rows.slice(index + 1)) await api.post(`/${kind}/${row.id}/not-duplicates/${other.id}`, undefined)
    },
    onSuccess: (_, group) =>
      updateGroups(queryClient, kind, (groups) => groups.filter((other) => groupKey(other) !== groupKey(group))),
  })
}
