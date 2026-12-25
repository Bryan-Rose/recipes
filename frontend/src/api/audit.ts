/** Hooks for checking recipes against the source they were imported from. */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { api } from './client'
import type { Audit, AuditOverview } from './types'

const OVERVIEW = ['audit-overview']

/**
 * The flagged recipes. Comparing a big collection takes many seconds, so `manual` keeps queryClient.ts from redoing it
 * after every change. Coming back to the page does, showing the last list meanwhile, and marking a recipe edits the list.
 */
export const useAuditOverview = (cookbookId: number | null) =>
  useQuery({
    queryKey: [...OVERVIEW, cookbookId],
    queryFn: () => api.get<AuditOverview>(`/audit/${cookbookId === null ? '' : `?cookbook_id=${cookbookId}`}`),
    meta: { manual: true },
    refetchOnReconnect: false,
  })

export const useAudit = (recipeId: number) =>
  useQuery({ queryKey: ['audit', recipeId], queryFn: () => api.get<Audit>(`/recipes/${recipeId}/audit`) })

/** Marks a recipe "Checked" as the page shows it (the fingerprint), or takes the mark back (null). */
export function useSetChecked(recipeId: number) {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (fingerprint: string | null): Promise<unknown> =>
      fingerprint === null
        ? api.delete(`/recipes/${recipeId}/checked`)
        : api.put(`/recipes/${recipeId}/checked`, { fingerprint }),
    onSuccess: async (_, fingerprint) => {
      // A list still being computed would bring the recipe back.
      await queryClient.cancelQueries({ queryKey: OVERVIEW })
      if (fingerprint === null) return queryClient.removeQueries({ queryKey: OVERVIEW })
      queryClient.setQueriesData<AuditOverview>({ queryKey: OVERVIEW }, (overview) => {
        if (!overview?.flagged.some((recipe) => recipe.id === recipeId)) return overview
        return {
          ...overview,
          flagged: overview.flagged.filter((recipe) => recipe.id !== recipeId),
          checked: overview.checked + 1,
        }
      })
    },
  })
}
