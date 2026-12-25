import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { expect, it } from 'vitest'

import App from '../App'
import type { AuditOverview } from '../api/types'
import { choose } from '../test/combobox'
import { renderWithProviders } from '../test/render'
import { server, signedIn } from '../test/server'

const flagged = (id: number, name: string, cookbook: string | null, flag_count = 1) => ({ id, name, cookbook, import_id: id + 100, flag_count })
const everything: AuditOverview = {
  flagged: [flagged(7, 'Pancakes', 'Dinner in One', 2), flagged(8, 'Waffles', null)],
  clean: 80,
  checked: 3,
  not_checkable: 2,
}
const nothing: AuditOverview = { flagged: [], clean: 80, checked: 0, not_checkable: 2 }

function open(answer: (cookbook: string | null) => AuditOverview, route = '/audit') {
  signedIn()
  server.use(
    http.get('/api/cookbooks/', () => HttpResponse.json([{ id: 9, name: 'Dinner in One' }])),
    http.get('/api/audit/', ({ request }) => HttpResponse.json(answer(new URL(request.url).searchParams.get('cookbook_id')))),
  )
  renderWithProviders(<App />, { route })
  return userEvent.setup()
}

const summary = () => screen.getByRole('status').textContent
const rows = () => screen.getAllByRole('listitem').map((row) => row.textContent)

it('lists the flagged recipes with a link to their original, and counts the rest', async () => {
  const user = open(() => everything, '/shopping')
  await user.click(await screen.findByRole('link', { name: 'Check recipes' }))
  expect(await screen.findByRole('link', { name: 'Pancakes' })).toHaveAttribute('href', '/imports/107')
  expect(rows()).toEqual(['Pancakes 2 differences, Dinner in One', 'Waffles 1 difference'])
  expect(summary()).toBe('2 recipes flagged, 80 clean, 3 marked as checked, 2 couldn’t be checked.')
})

it('limits the list to one cookbook', async () => {
  const user = open((cookbook) => (cookbook === '9' ? nothing : everything))
  await screen.findByRole('link', { name: 'Waffles' })
  await choose(user, screen.getByLabelText('Cookbook'), 'Dinner in One')
  await waitFor(() => expect(summary()).toBe('Nothing is flagged, 80 clean, 0 marked as checked, 2 couldn’t be checked.'))
  expect(screen.queryByRole('list', { name: 'Flagged recipes' })).not.toBeInTheDocument()
})

it('takes a cookbook from the address', async () => {
  open((cookbook) => (cookbook === '9' ? nothing : everything), '/audit?cookbook=9')
  expect(await screen.findByText(/^Nothing is flagged/)).toBeInTheDocument()
})

it('drops a recipe marked as checked at once, before the collection is compared again', async () => {
  let loads = 0
  const user = open(() => everything)
  server.use(
    http.get('/api/audit/', async () => {
      loads += 1
      if (loads > 1) await new Promise(() => {}) // still comparing
      return HttpResponse.json(everything)
    }),
    http.get('/api/imports/107', () =>
      HttpResponse.json({ id: 107, created_at: '2026-12-25T12:00:00Z', source: 'text', recipe: { id: 7, name: 'Pancakes' }, original_parts: 1, text: '1 egg' }),
    ),
    http.get('/api/recipes/7', () => HttpResponse.json({ id: 7, recipe_ingredients: [], steps: [], notes: null })),
    http.get('/api/recipes/7/audit', () =>
      HttpResponse.json({ status: 'flagged', reason: null, flags: [{ kind: 'amount', source: 'a', recipe: 'b', origin: 'draft' }], checked: false, fingerprint: 'f' }),
    ),
    http.put('/api/recipes/7/checked', () => HttpResponse.json({})),
  )
  await user.click(await screen.findByRole('link', { name: 'Pancakes' }))
  await user.click(await screen.findByRole('button', { name: 'Mark as checked' }))
  await waitFor(() => expect(screen.getByRole('button', { name: 'Mark as checked' })).toBeEnabled())
  expect(loads).toBe(1) // not redone by the change itself
  await user.click(screen.getByRole('link', { name: '← Check recipes' }))
  await waitFor(() => expect(summary()).toMatch(/^1 recipe flagged, 80 clean, 4 marked as checked, .* Checking again…$/))
  const list = within(screen.getByRole('list', { name: 'Flagged recipes' }))
  expect(list.getAllByRole('link').map((link) => link.textContent)).toEqual(['Waffles'])
})
