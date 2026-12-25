import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { beforeEach, expect, it } from 'vitest'

import App from '../App'
import type { Audit, ImportDetail, Recipe } from '../api/types'
import { renderWithProviders } from '../test/render'
import { server, signedIn } from '../test/server'

const detail: ImportDetail = {
  id: 3,
  created_at: '2026-11-24T12:00:00Z',
  source: 'text',
  outcome: 'draft',
  recipe: { id: 7, name: 'Pancakes' },
  saved: true,
  model: 'claude-sonnet-5-5',
  input_tokens: 2000,
  output_tokens: 500,
  cost_usd: 0.01,
  original_parts: 1,
  page_url: null,
  book_file: null,
  text: 'Pancakes\n2 cups flour',
}

const clean: Audit = { status: 'clean', reason: null, flags: [], checked: false, fingerprint: 'f0' }
const flagged: Audit = {
  status: 'flagged',
  reason: null,
  flags: [
    { kind: 'amount', source: '2 cups flour', recipe: '3 cup flour', origin: 'draft' },
    { kind: 'missing_step', source: 'Rest the batter.', recipe: null, origin: 'later' },
    { kind: 'extra_line', source: null, recipe: '1 cup sugar', origin: 'unknown' },
  ],
  checked: false,
  fingerprint: 'f1',
}

const recipe = {
  id: 7,
  name: 'Pancakes',
  servings: 4,
  notes: 'Keeps a day.',
  recipe_ingredients: [
    {
      id: 1,
      ingredient: { id: 1, name: 'flour', aliases: [] },
      measurement: { id: 1, name: 'cup', aliases: [] },
      preparation: null,
      amount_numerator: 3,
      amount_denominator: 1,
      group: null,
      note: 'sifted',
    },
  ],
  steps: [{ id: 1, text: 'Mix and fry.' }],
  requirements: [],
  tags: [],
} as unknown as Recipe

function show(data: ImportDetail, audit: Audit = clean) {
  server.use(
    http.get('/api/imports/3', () => HttpResponse.json(data)),
    http.get('/api/recipes/7', () => HttpResponse.json(recipe)),
    http.get('/api/recipes/7/audit', () => HttpResponse.json(audit)),
  )
  renderWithProviders(<App />, { route: '/imports/3' })
}

beforeEach(() => signedIn())

it('opens the editor, which leads back to the check as it is after the fix', async () => {
  show(detail, flagged)
  server.use(
    ...['cookbooks', 'authors', 'tags', 'ingredients', 'measurements', 'preparations'].map((kind) =>
      http.get(`/api/${kind}/`, () => HttpResponse.json([])),
    ),
  )
  const user = userEvent.setup()
  await screen.findByText('3 differences from the source.')
  await user.click(screen.getByRole('link', { name: 'Edit recipe' }))
  expect(await screen.findByRole('heading', { name: 'Edit recipe' })).toBeInTheDocument()
  expect(screen.getByRole('link', { name: '← Back to the original import' })).toHaveAttribute('href', '/imports/3')

  server.use(http.get('/api/recipes/7/audit', () => HttpResponse.json(clean)))
  await user.click(screen.getByRole('button', { name: 'Done' }))
  expect(await screen.findByText(/^No differences found/)).toBeInTheDocument()
})

it('shows the pasted text and the recipe saved from it', async () => {
  show(detail)
  expect(await screen.findByRole('heading', { name: 'Original import' })).toBeInTheDocument()
  expect(screen.getByText(/2 cups flour/)).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'Pancakes' })).toHaveAttribute('href', '/recipes/7')
})

it('shows each photo in page order', async () => {
  show({ ...detail, source: 'photos', original_parts: 2, text: null })
  expect(await screen.findByRole('img', { name: 'Page 1' })).toHaveAttribute('src', '/api/imports/3/original/0')
  expect(screen.getByRole('img', { name: 'Page 2' })).toHaveAttribute('src', '/api/imports/3/original/1')
})

it('links to the page and to its HTML as downloaded', async () => {
  show({ ...detail, source: 'url', recipe: null, saved: false, page_url: 'https://example.com/pancakes' })
  expect(await screen.findByRole('link', { name: 'https://example.com/pancakes' })).toHaveAttribute(
    'href',
    'https://example.com/pancakes',
  )
  expect(screen.getByRole('link', { name: "The page's HTML" })).toHaveAttribute('href', '/api/imports/3/original/0')
  expect(screen.getByText(/2 cups flour/)).toBeInTheDocument()
  expect(screen.getByText(/not saved/)).toBeInTheDocument()
  // Nothing to compare: the source alone.
  expect(screen.queryByRole('region')).not.toBeInTheDocument()
})

it('shows the text read from a cookbook, and links to its HTML', async () => {
  show({ ...detail, source: 'cookbook', original_parts: 2, book_file: 'Dinner_in_One.epub' })
  expect(await screen.findByText(/From Dinner_in_One\.epub/)).toBeInTheDocument()
  expect(screen.getByText(/^Cookbook, /)).toBeInTheDocument()
  expect(screen.getByText(/2 cups flour/)).toBeInTheDocument()
  expect(screen.getByRole('link', { name: "The recipe's HTML" })).toHaveAttribute('href', '/api/imports/3/original/1')
})

it('says when an import is from before originals were kept', async () => {
  show({ ...detail, original_parts: 0, text: null })
  expect(await screen.findByText('This import is from before originals were kept.')).toBeInTheDocument()
})

it("says when a text import's file is missing", async () => {
  show({ ...detail, text: null })
  expect(await screen.findByText("The text's file is missing from the server.")).toBeInTheDocument()
})

it('shows the source beside the recipe with each difference and when it arose', async () => {
  show(detail, flagged)
  expect(await screen.findByText('3 differences from the source.')).toBeInTheDocument()
  const flags = within(screen.getByRole('list', { name: 'Differences' })).getAllByRole('listitem')
  expect(flags.map((flag) => flag.textContent)).toEqual([
    'Another amount or unit Already in Claude’s draftSource: 2 cups flourRecipe: 3 cup flour',
    'Missing from the method Changed after Claude’s draftSource: Rest the batter.',
    'Ingredient not in the source Not known whether it was in Claude’s draftRecipe: 1 cup sugar',
  ])
  expect(within(screen.getByRole('region', { name: 'Source' })).getByText(/2 cups flour/)).toBeInTheDocument()
  const saved = within(screen.getByRole('region', { name: 'Recipe' }))
  expect(await saved.findByText('Mix and fry.')).toBeInTheDocument()
  expect(saved.getByText('(sifted)')).toBeInTheDocument()
  expect(saved.getByText('Keeps a day.')).toBeInTheDocument()
})

it('says when nothing differs, without a button', async () => {
  show(detail)
  expect(await screen.findByText(/No differences found\./)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /check/i })).not.toBeInTheDocument()
})

it("shows a photo import's photos beside the recipe and says it can't be checked", async () => {
  show({ ...detail, source: 'photos', text: null }, { ...clean, status: 'not_checkable', reason: 'photos' })
  expect(await screen.findByText('Can’t be checked automatically: the source is photos.')).toBeInTheDocument()
  expect(within(screen.getByRole('region', { name: 'Source' })).getByRole('img', { name: 'Page 1' })).toBeInTheDocument()
  expect(await screen.findByText('Mix and fry.')).toBeInTheDocument()
})

it('marks a flagged recipe as checked and takes it back', async () => {
  const sent: unknown[] = []
  let audit = flagged
  show(detail)
  server.use(
    http.get('/api/recipes/7/audit', () => HttpResponse.json(audit)),
    http.put('/api/recipes/7/checked', async ({ request }) => {
      sent.push(await request.json())
      audit = { ...flagged, checked: true }
      return HttpResponse.json(audit)
    }),
    http.delete('/api/recipes/7/checked', () => {
      sent.push('taken back')
      audit = flagged
      return new HttpResponse(null, { status: 204 })
    }),
  )
  await userEvent.click(await screen.findByRole('button', { name: 'Mark as checked' }))
  expect(await screen.findByText('3 differences from the source, marked as checked.')).toBeInTheDocument()
  await userEvent.click(await screen.findByRole('button', { name: 'Take the mark back' }))
  expect(await screen.findByText('3 differences from the source.')).toBeInTheDocument()
  expect(sent).toEqual([{ fingerprint: 'f1' }, 'taken back'])
})

it('shows the recipe as it is now when a mark is refused', async () => {
  let audit = flagged
  show(detail)
  server.use(
    http.get('/api/recipes/7/audit', () => HttpResponse.json(audit)),
    http.put('/api/recipes/7/checked', () => {
      audit = { ...flagged, flags: [{ kind: 'amount', source: '1 egg', recipe: '2 whole egg', origin: 'later' }], fingerprint: 'f2' }
      return HttpResponse.json({ detail: 'It changed since this page was loaded' }, { status: 409 })
    }),
  )
  await userEvent.click(await screen.findByRole('button', { name: 'Mark as checked' }))
  expect(await screen.findByText('Couldn’t save the mark: It changed since this page was loaded')).toBeInTheDocument()
  await waitFor(() => expect(screen.getByText('Recipe: 2 whole egg')).toBeInTheDocument())
  expect(screen.getByText('1 difference from the source.')).toBeInTheDocument()
})
