import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it } from 'vitest'

import App from '../App'
import type { DuplicateMerge } from '../api/types'
import { choose } from '../test/combobox'
import { renderWithProviders } from '../test/render'
import { server, signedIn } from '../test/server'

type Row = [id: number, name: string, recipes: number]
const group = (...rows: Row[]) => ({ rows: rows.map(([id, name, recipe_count]) => ({ id, name, recipe_count })) })

const scallions = group([1, 'scallion', 11], [2, 'scallions', 3])
const chilies = group([3, 'chilli flake', 4], [4, 'chili flake', 2], [5, 'chili flakes, smoked', 1])
const potatoes = [group([6, 'yukon gold potato', 5], [7, 'potato', 2]), group([8, 'russet potato', 3], [7, 'potato', 2])]

/** Opens the page on these groups. `loads` lists the cookbook each request asked for; `merges` what each merge sent. */
function open(groups: ReturnType<typeof group>[], kind = 'ingredients') {
  const loads: (string | null)[] = []
  const merges: DuplicateMerge[] = []
  signedIn()
  server.use(
    http.get('/api/cookbooks/', () => HttpResponse.json([{ id: 9, name: 'Dinner in One' }])),
    http.get(`/api/${kind}/duplicates`, ({ request }) => {
      loads.push(new URL(request.url).searchParams.get('cookbook_id'))
      return HttpResponse.json(groups)
    }),
    http.post(`/api/${kind}/duplicates/merge`, async ({ request }) => {
      const merge = (await request.json()) as DuplicateMerge
      merges.push(merge)
      return HttpResponse.json({ kept: { id: merge.keep_id, name: merge.keep_name ?? 'kept' }, removed_ids: merge.merge_ids })
    }),
  )
  renderWithProviders(<App />, { route: `/lookups/duplicates/${kind}` })
  return { user: userEvent.setup(), loads, merges }
}

const card = async (name: string) => within(await screen.findByRole('listitem', { name }))
const suggestions = () => screen.getByText(/suggest/, { selector: '[role=status]' }).textContent

describe('duplicates', () => {
  it('is linked from the lookups, with a tab per kind but authors', async () => {
    signedIn()
    server.use(
      http.get('/api/measurements/duplicates', () => HttpResponse.json([])),
      http.get('/api/cookbooks/', () => HttpResponse.json([])),
    )
    renderWithProviders(<App />, { route: '/lookups/measurements' })
    await userEvent.click(await screen.findByRole('link', { name: 'Find duplicates' }))

    expect(await screen.findByText('No duplicates suggested.')).toBeInTheDocument()
    const tabs = within(screen.getByRole('navigation', { name: 'Lookup types' }))
    expect(tabs.getAllByRole('link').map((tab) => tab.textContent)).toEqual(['Ingredients', 'Measurements', 'Preparations'])
    expect(tabs.getByRole('link', { name: 'Measurements' })).toHaveAttribute('aria-current', 'page')
  })

  it('shows names with their use, ticked, and keeps the most used one', async () => {
    const { user, merges } = open([scallions])
    const names = await card('scallion, scallions')

    expect(names.getByRole('checkbox', { name: 'scallion (11)' })).toBeChecked()
    expect(names.getByRole('checkbox', { name: 'scallions (3)' })).toBeChecked()
    expect(names.getByLabelText('Keep')).toHaveValue('scallion')
    await user.click(names.getByRole('button', { name: 'Merge' }))

    // No confirm, and nothing recomputed: the group just leaves the list.
    expect(await screen.findByText('No duplicates suggested.')).toBeInTheDocument()
    expect(merges).toEqual([{ keep_id: 1, keep_name: null, merge_ids: [2], not_same_ids: [] }])
  })

  it('recomputes on request and for another cookbook, not after a merge', async () => {
    const { user, loads } = open([scallions, chilies])
    await user.click((await card('scallion, scallions')).getByRole('button', { name: 'Merge' }))
    await waitFor(() => expect(suggestions()).toBe('1 suggestion'))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Recompute' })).toBeEnabled())
    expect(loads).toEqual([null])

    await user.click(screen.getByRole('button', { name: 'Recompute' }))
    await waitFor(() => expect(suggestions()).toBe('2 suggestions'))
    await choose(user, screen.getByLabelText('New names from'), 'Dinner in One')
    await waitFor(() => expect(loads).toEqual([null, null, '9']))
  })

  it('takes every group that names a merged row off the list', async () => {
    const { user } = open([...potatoes, scallions])
    await user.click((await card('yukon gold potato, potato')).getByRole('button', { name: 'Merge' }))
    await waitFor(() => expect(suggestions()).toBe('1 suggestion'))
    expect(screen.queryByRole('listitem', { name: 'russet potato, potato' })).not.toBeInTheDocument()
  })

  it('leaves unticked names out and moves the keep box off one', async () => {
    const { user, merges } = open([chilies])
    const names = await card('chilli flake, chili flake, chili flakes, smoked')

    await user.click(names.getByRole('checkbox', { name: 'chilli flake (4)' }))
    expect(names.getByLabelText('Keep')).toHaveValue('chili flake')
    // The same for a name picked in the box, not only the one it started with.
    await user.clear(names.getByLabelText('Keep'))
    await user.type(names.getByLabelText('Keep'), 'chili flakes, smoked')
    await user.click(names.getByRole('checkbox', { name: 'chili flakes, smoked (1)' }))
    expect(names.getByLabelText('Keep')).toHaveValue('chili flake')
    await user.click(names.getByRole('checkbox', { name: 'chili flakes, smoked (1)' }))
    await user.click(names.getByRole('button', { name: 'Merge' }))

    await expect.poll(() => merges).toEqual([{ keep_id: 4, keep_name: null, merge_ids: [5], not_same_ids: [3] }])
  })

  it('ticks a group name typed in the keep box, and sends any other text as a new name', async () => {
    const { user, merges } = open([scallions, chilies])
    const pair = await card('scallion, scallions')
    await user.click(pair.getByRole('checkbox', { name: 'scallions (3)' }))
    await user.clear(pair.getByLabelText('Keep'))
    // Submitted from the box itself, before it blurs.
    await user.type(pair.getByLabelText('Keep'), 'scallions{Enter}')
    await expect.poll(() => merges).toEqual([{ keep_id: 2, keep_name: null, merge_ids: [1], not_same_ids: [] }])

    const chili = await card('chilli flake, chili flake, chili flakes, smoked')
    await user.clear(chili.getByLabelText('Keep'))
    expect(chili.getByRole('button', { name: 'Merge' })).toBeDisabled()
    await user.type(chili.getByLabelText('Keep'), ' red pepper flake ')
    await user.click(chili.getByRole('button', { name: 'Merge' }))
    await expect.poll(() => merges[1]).toEqual({ keep_id: 3, keep_name: 'red pepper flake', merge_ids: [4, 5], not_same_ids: [] })
  })

  it("doesn't tick a left-out name while typing past it", async () => {
    const { user } = open([scallions])
    const pair = await card('scallion, scallions')
    await user.click(pair.getByRole('checkbox', { name: 'scallion (11)' }))
    await user.clear(pair.getByLabelText('Keep'))
    await user.type(pair.getByLabelText('Keep'), 'scallions')
    expect(pair.getByRole('checkbox', { name: 'scallion (11)' })).not.toBeChecked()
  })

  it("can't merge with nothing ticked, even with a typed name", async () => {
    const { user } = open([scallions])
    const pair = await card('scallion, scallions')
    await user.clear(pair.getByLabelText('Keep'))
    await user.type(pair.getByLabelText('Keep'), 'green onion')
    await user.click(pair.getByRole('checkbox', { name: 'scallion (11)' }))
    expect(pair.getByRole('button', { name: 'Merge' })).toBeEnabled()
    await user.click(pair.getByRole('checkbox', { name: 'scallions (3)' }))
    expect(pair.getByRole('button', { name: 'Merge' })).toBeDisabled()
  })

  it('stores every pair of a group marked not the same', async () => {
    const { user } = open([chilies, scallions])
    const pairs: string[] = []
    server.use(
      http.post('/api/ingredients/:a/not-duplicates/:b', ({ params }) => {
        pairs.push(`${params.a}-${params.b}`)
        return new HttpResponse(null, { status: 204 })
      }),
    )
    await user.click((await card('chilli flake, chili flake, chili flakes, smoked')).getByRole('button', { name: 'Not the same' }))
    await waitFor(() => expect(suggestions()).toBe('1 suggestion'))
    expect(pairs).toEqual(['3-4', '3-5', '4-5'])
  })

  it('shows why a merge failed and keeps the group', async () => {
    const { user } = open([scallions])
    server.use(http.post('/api/ingredients/duplicates/merge', () => HttpResponse.json({ detail: 'Already exists' }, { status: 409 })))
    const pair = await card('scallion, scallions')
    await user.click(pair.getByRole('button', { name: 'Merge' }))
    expect(await pair.findByText('Already exists')).toBeInTheDocument()
    expect(suggestions()).toBe('1 suggestion')
  })

  it('shows the recipe lines that use each name', async () => {
    const { user } = open([scallions])
    const line = {
      id: 1,
      ingredient: { id: 2, name: 'scallions', aliases: [] },
      measurement: { id: 1, name: 'whole', aliases: [] },
      preparation: { id: 1, name: 'thinly sliced', aliases: [] },
      amount_numerator: 2,
      amount_denominator: 1,
      group: null,
      note: null,
    }
    server.use(
      http.get('/api/ingredients/1/uses', () => HttpResponse.json([])),
      http.get('/api/ingredients/2/uses', () =>
        HttpResponse.json([{ line, recipe: { id: 30, name: 'Crispy Rice', cookbook: { id: 9, name: 'Dinner in One' }, cookbook_page: 42 } }]),
      ),
    )
    const pair = await card('scallion, scallions')
    await user.click(pair.getByRole('button', { name: 'Show recipes' }))

    const item = within(await pair.findByRole('list', { name: 'Recipes using scallions' })).getByRole('listitem')
    expect(item).toHaveTextContent('2 scallions, thinly sliced — Crispy Rice, Dinner in One, page 42')
    expect(within(item).getByRole('link', { name: 'Crispy Rice' })).toHaveAttribute('href', '/recipes/30')
    expect(pair.getByText('No recipe uses it.')).toBeInTheDocument()
  })

  it('merges the selected groups after one summary, skipping one whose name is gone', async () => {
    const { user, merges } = open([...potatoes, chilies])
    // "potato" goes in the first merge, and the second group names it too.
    for (const name of ['yukon gold potato, potato', 'russet potato, potato', 'chilli flake, chili flake, chili flakes, smoked'])
      await user.click((await card(name)).getByRole('checkbox', { name: 'Select' }))
    await user.click((await card('chilli flake, chili flake, chili flakes, smoked')).getByRole('checkbox', { name: 'chili flakes, smoked (1)' }))

    await user.click(screen.getByRole('button', { name: 'Merge 3 selected' }))
    const summary = within(screen.getByRole('region', { name: 'Confirm merges' }))
    expect(summary.getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      '“potato” into “yukon gold potato” (2 recipes)',
      '“potato” into “russet potato” (2 recipes)',
      '“chili flake” into “chilli flake” (2 recipes); not the same: “chili flakes, smoked”',
    ])
    expect(merges).toEqual([])
    await user.click(summary.getByRole('button', { name: 'Merge 3 groups' }))

    expect(await screen.findByText('2 groups merged, 1 skipped, 0 failed.')).toBeInTheDocument()
    expect(merges.map((merge) => merge.keep_id)).toEqual([6, 3])
    expect(suggestions()).toBe('No duplicates suggested.')
  })

  it('merges the rest when one selected group fails, and lists that one', async () => {
    const { user } = open([scallions, chilies])
    server.use(
      http.post(
        '/api/ingredients/duplicates/merge',
        () => HttpResponse.json({ detail: 'Already exists' }, { status: 409 }),
        { once: true },
      ),
    )
    for (const name of ['scallion, scallions', 'chilli flake, chili flake, chili flakes, smoked'])
      await user.click((await card(name)).getByRole('checkbox', { name: 'Select' }))
    await user.click(screen.getByRole('button', { name: 'Merge 2 selected' }))
    await user.click(screen.getByRole('button', { name: 'Merge 2 groups' }))

    expect(await screen.findByText('1 group merged, 0 skipped, 1 failed.')).toBeInTheDocument()
    expect(screen.getByText('“scallions” into “scallion” (3 recipes): Already exists')).toBeInTheDocument()
    expect(screen.getByRole('listitem', { name: 'scallion, scallions' })).toBeInTheDocument()
    expect(suggestions()).toBe('1 suggestion')
  })

  it('shows a long list a page at a time, counting all of it', async () => {
    const { user } = open(Array.from({ length: 60 }, (_, i) => group([i * 2 + 1, `name ${i}`, 0], [i * 2 + 2, `names ${i}`, 0])))
    await card('name 0, names 0')
    expect(suggestions()).toBe('60 suggestions')
    expect(screen.queryByRole('listitem', { name: 'name 59, names 59' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Show more' }))
    expect(screen.getByRole('listitem', { name: 'name 59, names 59' })).toBeInTheDocument()
  })
})
