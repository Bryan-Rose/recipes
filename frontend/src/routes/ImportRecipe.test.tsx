import { screen, waitFor, within } from '@testing-library/react'
import userEvent, { type UserEvent } from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest'

import App from '../App'
import type { RecipeCreate, RecipeImport } from '../api/types'
import { choose } from '../test/combobox'
import { renderWithProviders } from '../test/render'
import { passwordOnly, server, signedIn } from '../test/server'

// jsdom has no canvas; a photo "converts" to its file name, and bad.heic can't be decoded.
// Base64 is passed through as the bytes (photos.test.ts covers the decoding); a recipe image
// converts to those bytes as text, and "bad" can't be decoded.
vi.mock('../components/photos', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../components/photos')>()),
  toJpeg: async (file: File) => (file.name === 'bad.heic' ? Promise.reject(new Error('decode')) : `jpeg:${file.name}`),
  base64Blob: (data: string) => new Blob([data]),
  toImageUpload: async (blob: Blob) => {
    const bytes = await blob.text()
    return bytes === 'bad' ? Promise.reject(new Error('decode')) : { full: `full:${bytes}`, thumb: `thumb:${bytes}` }
  },
}))
const photo = (name: string) => new File(['x'], name, { type: 'image/jpeg' })

const draft: RecipeImport = {
  name: 'Leek soup',
  servings: 4,
  active_cook_time: 20,
  inactive_cook_time: 30,
  notes: 'Range 2-3 leeks: used 3.',
  author: null,
  author_id: null,
  ingredients: [
    {
      ...{ amount_numerator: 3, amount_denominator: 1, measurement: 'whole', ingredient: 'leek', preparation: 'sliced', group: null, note: null },
      ...{ ingredient_id: null, measurement_id: null, preparation_id: null },
    },
    {
      ...{ amount_numerator: 1, amount_denominator: 2, measurement: 'Cups', ingredient: 'leek', preparation: null, group: null, note: null },
      // The server matched "Cups" to the measurement "cup".
      ...{ ingredient_id: null, measurement_id: 2, preparation_id: null },
    },
  ],
  requirements: ['Large pot'],
  steps: ['Sweat the leeks.', 'Simmer.'],
  usage: { model: 'claude-sonnet-5-5', input_tokens: 2400, output_tokens: 610, cost_usd: 0.0109 },
  import_id: 5,
}

beforeEach(() => {
  signedIn()
  server.use(
    http.get('/api/auth/config', () => HttpResponse.json({ ...passwordOnly, recipe_import: true })),
    http.get('/api/cookbooks/', () => HttpResponse.json([])),
    http.get('/api/measurements/', () => HttpResponse.json([{ id: 2, name: 'cup' }])),
  )
})

async function readRecipe(text = 'Leek soup\n3 leeks, sliced') {
  const user = userEvent.setup()
  renderWithProviders(<App />, { route: '/' })
  await user.click(await screen.findByRole('link', { name: 'Import' }))
  await user.type(screen.getByLabelText('Recipe text'), text)
  await user.click(screen.getByRole('button', { name: 'Read recipe' }))
  return user
}

it('is offered only when import is set up', async () => {
  server.use(http.get('/api/auth/config', () => HttpResponse.json(passwordOnly)))
  renderWithProviders(<App />, { route: '/' })
  expect(await screen.findByRole('link', { name: 'New recipe' })).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'Import' })).not.toBeInTheDocument()
})

it('offers Import and New recipe as single links, with no button inside', async () => {
  renderWithProviders(<App />, { route: '/' })
  for (const name of ['Import', 'New recipe']) {
    const link = await screen.findByRole('link', { name })
    expect(within(link).queryByRole('button')).not.toBeInTheDocument()
  }
})

it('sends a deep link back to the list when import is off', async () => {
  server.use(http.get('/api/auth/config', () => HttpResponse.json(passwordOnly)))
  renderWithProviders(<App />, { route: '/recipes/import' })
  expect(await screen.findByRole('link', { name: 'New recipe' })).toBeInTheDocument()
  expect(screen.queryByLabelText('Recipe text')).not.toBeInTheDocument()
})

it('reviews the draft beside the source and creates new lookups once on save', async () => {
  let sentText: unknown
  const created: Record<string, string[]> = { ingredients: [], measurements: [], preparations: [] }
  let saved: RecipeCreate | undefined
  server.use(
    http.post('/api/imports/text', async ({ request }) => {
      sentText = await request.json()
      return HttpResponse.json(draft)
    }),
    http.post('/api/recipes/', async ({ request }) => {
      saved = (await request.json()) as RecipeCreate
      return HttpResponse.json({ id: 7 }, { status: 201 })
    }),
    http.post('/api/:kind/', async ({ request, params }) => {
      const { name } = (await request.json()) as { name: string }
      const kind = String(params.kind)
      created[kind].push(name)
      return HttpResponse.json({ id: { ingredients: 10, measurements: 20, preparations: 30 }[kind], name }, { status: 201 })
    }),
    http.get('/api/recipes/7', () => HttpResponse.json({ detail: 'not under test' }, { status: 404 })),
  )
  const user = await readRecipe()

  expect(await screen.findByRole('heading', { name: 'Review import' })).toBeInTheDocument()
  expect(sentText).toEqual({ text: 'Leek soup\n3 leeks, sliced' })
  expect(within(screen.getByRole('complementary')).getByText(/3 leeks, sliced/)).toBeInTheDocument()
  expect(screen.getByText('Read by claude-sonnet-5-5: 2,400 tokens in, 610 out, costing $0.011.')).toBeInTheDocument()
  expect(screen.getByLabelText('Name')).toHaveValue('Leek soup')
  expect(screen.getAllByText('New: “leek”, added when you save.', { exact: false })).toHaveLength(2)
  expect(screen.getAllByLabelText('Measurement')[1]).toHaveDisplayValue('cup')
  // "whole" is new too; the review can settle it with an existing row instead.
  await choose(user, screen.getAllByLabelText('Measurement')[0], 'cup')
  expect(screen.getByDisplayValue('Sweat the leeks.')).toBeInTheDocument()

  await user.click(screen.getByRole('button', { name: 'Save recipe' }))

  await waitFor(() => expect(saved).toBeDefined())
  expect(created).toEqual({ ingredients: ['leek'], measurements: [], preparations: ['sliced'] })
  expect(saved).toMatchObject({
    name: 'Leek soup',
    import_id: 5,
    servings: 4,
    notes: 'Range 2-3 leeks: used 3.',
    requirements: [{ name: 'Large pot' }],
    steps: [{ text: 'Sweat the leeks.' }, { text: 'Simmer.' }],
    recipe_ingredients: [
      { ingredient_id: 10, measurement_id: 2, preparation_id: 30, amount_numerator: 3, amount_denominator: 1 },
      { ingredient_id: 10, measurement_id: 2, preparation_id: null, amount_numerator: 1, amount_denominator: 2 },
    ],
  })
  expect(saved?.recipe_ingredients?.[0]).not.toHaveProperty('pending')
  // Lands on the new recipe (its load is stubbed out).
  expect(await screen.findByText(/Couldn.t load this recipe/)).toBeInTheDocument()
})

it('saves the imported groups, notes and a new author, with tags only as picked', async () => {
  let saved: RecipeCreate | undefined
  const authors: string[] = []
  const withFields: RecipeImport = {
    ...draft,
    author: 'Ana Roux',
    ingredients: [{ ...draft.ingredients[1], ingredient_id: 1, group: 'Base', note: '2-3' }],
  }
  server.use(
    http.get('/api/ingredients/', () => HttpResponse.json([{ id: 1, name: 'leek' }])),
    http.get('/api/tags/', () => HttpResponse.json([{ id: 4, name: 'Soup' }])),
    http.post('/api/imports/text', () => HttpResponse.json(withFields)),
    http.post('/api/authors/', async ({ request }) => {
      const { name } = (await request.json()) as { name: string }
      authors.push(name)
      return HttpResponse.json({ id: 9, name }, { status: 201 })
    }),
    http.post('/api/recipes/', async ({ request }) => {
      saved = (await request.json()) as RecipeCreate
      return HttpResponse.json({ id: 7 }, { status: 201 })
    }),
    http.get('/api/recipes/7', () => HttpResponse.json({ detail: 'not under test' }, { status: 404 })),
  )
  const user = await readRecipe()

  expect(await screen.findByText('New: “Ana Roux”, added when you save.', { exact: false })).toBeInTheDocument()
  // An import never tags; the user does.
  expect(screen.queryByRole('list', { name: 'Tags' })).not.toBeInTheDocument()
  await choose(user, screen.getByLabelText('Tag'), 'Soup')
  expect(within(screen.getByRole('list', { name: 'Tags' })).getByText('Soup')).toBeInTheDocument()
  expect(screen.getByLabelText('Group')).toHaveValue('Base')
  expect(screen.getByLabelText('Note')).toHaveValue('2-3')
  await user.click(screen.getByRole('button', { name: 'Save recipe' }))

  await waitFor(() => expect(saved).toBeDefined())
  expect(authors).toEqual(['Ana Roux'])
  expect(saved).toMatchObject({ author_id: 9, tag_ids: [4], recipe_ingredients: [{ group: 'Base', note: '2-3' }] })
  // Wait for the move to the new recipe, so its load doesn't land in the next test.
  expect(await screen.findByText(/Couldn.t load this recipe/)).toBeInTheDocument()
})

it('drops an imported author when the recipe gets a cookbook', async () => {
  let saved: RecipeCreate | undefined
  server.use(
    http.get('/api/cookbooks/', () =>
      HttpResponse.json([{ id: 3, name: 'Soups', author: { id: 1, name: 'Bo' }, created_at: '', recipe_count: 0, image: null }]),
    ),
    http.post('/api/imports/text', () => HttpResponse.json({ ...draft, author: 'Ana Roux', ingredients: [] })),
    http.post('/api/recipes/', async ({ request }) => {
      saved = (await request.json()) as RecipeCreate
      return HttpResponse.json({ id: 7 }, { status: 201 })
    }),
    http.get('/api/recipes/7', () => HttpResponse.json({ detail: 'not under test' }, { status: 404 })),
  )
  const user = await readRecipe()

  await screen.findByText('New: “Ana Roux”, added when you save.', { exact: false })
  await choose(user, screen.getByLabelText('Cookbook'), 'Soups — Bo')
  expect(screen.queryByLabelText('Author')).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Save recipe' }))

  // No POST /api/authors/ handler: creating the author would fail the test as an unmocked request.
  await waitFor(() => expect(saved).toMatchObject({ cookbook_id: 3, author_id: null }))
  expect(await screen.findByText(/Couldn.t load this recipe/)).toBeInTheDocument()
})

it("can drop a pending name with Don't add", async () => {
  server.use(http.post('/api/imports/text', () => HttpResponse.json(draft)))
  const user = await readRecipe()
  await screen.findByRole('heading', { name: 'Review import' })

  const [first] = screen.getAllByText(/New: “sliced”/)
  await user.click(within(first).getByRole('button', { name: 'Don’t add' }))

  expect(screen.queryByText(/New: “sliced”/)).not.toBeInTheDocument()
})

it('warns when a recipe with that name exists', async () => {
  server.use(
    http.post('/api/imports/text', () => HttpResponse.json(draft)),
    http.get('/api/recipes/', () =>
      HttpResponse.json([
        {
          id: 3,
          name: 'LEEK SOUP',
          cookbook_id: null,
          cookbook_page: null,
          cookbook: null,
          active_cook_time: null,
          inactive_cook_time: null,
          created_at: '2026-01-01T00:00:00Z',
          tags: [],
          ingredient_names: [],
          step_count: 0,
          image: null,
        },
      ]),
    ),
  )
  const user = await readRecipe()

  expect(await screen.findByRole('link', { name: 'A recipe called “LEEK SOUP”' })).toHaveAttribute('href', '/recipes/3')
  // Saving would 409 after creating the pending lookups, so it's blocked until renamed.
  expect(screen.getByRole('button', { name: 'Save recipe' })).toBeDisabled()
  await user.type(screen.getByLabelText('Name'), ' II')
  expect(screen.queryByRole('link', { name: /A recipe called/ })).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Save recipe' })).toBeEnabled()
})

it('shows a failed parse and keeps the text', async () => {
  server.use(
    http.post('/api/imports/text', () =>
      HttpResponse.json({ detail: 'The recipe reader isn’t responding; try again' }, { status: 502 }),
    ),
  )
  await readRecipe('Leek soup')

  expect(await screen.findByText('The recipe reader isn’t responding; try again')).toBeInTheDocument()
  expect(screen.getByLabelText('Recipe text')).toHaveValue('Leek soup')
})

it('says when the cost is unknown', async () => {
  server.use(
    http.post('/api/imports/text', () =>
      HttpResponse.json({ ...draft, usage: { ...draft.usage, model: 'claude-future-9', cost_usd: null } }),
    ),
  )
  await readRecipe()

  expect(await screen.findByText(/Read by claude-future-9: .* costing an unknown amount/)).toBeInTheDocument()
})

it('shows a failed lookup create on save and lets you retry', async () => {
  let recipePosts = 0
  server.use(
    http.post('/api/imports/text', () => HttpResponse.json(draft)),
    http.post('/api/recipes/', () => {
      recipePosts += 1
      return HttpResponse.json({ id: 7 }, { status: 201 })
    }),
    http.post('/api/:kind/', () => HttpResponse.json({ detail: 'Database is down' }, { status: 500 })),
  )
  const user = await readRecipe()
  await screen.findByRole('heading', { name: 'Review import' })

  await user.click(screen.getByRole('button', { name: 'Save recipe' }))

  expect(await screen.findByText('Database is down')).toBeInTheDocument()
  expect(recipePosts).toBe(0)
  expect(screen.getByRole('button', { name: 'Save recipe' })).toBeEnabled()
})

it('keeps Save off until the recipe list is there to check for duplicates', async () => {
  server.use(
    http.post('/api/imports/text', () => HttpResponse.json(draft)),
    http.get('/api/recipes/', () => HttpResponse.json({ detail: 'Database is down' }, { status: 500 })),
  )
  // Opened directly, so the list page never loaded the recipes.
  const user = userEvent.setup()
  renderWithProviders(<App />, { route: '/recipes/import' })
  await user.type(await screen.findByLabelText('Recipe text'), 'Leek soup')
  await user.click(screen.getByRole('button', { name: 'Read recipe' }))
  await screen.findByRole('heading', { name: 'Review import' })

  expect(screen.getByRole('button', { name: 'Save recipe' })).toBeDisabled()
  expect(await screen.findByText('Couldn’t load recipes to check the name: Database is down')).toBeInTheDocument()
})

it('goes back to the pasted text from the review', async () => {
  server.use(http.post('/api/imports/text', () => HttpResponse.json(draft)))
  const user = await readRecipe('Leek soup')
  await screen.findByRole('heading', { name: 'Review import' })

  const confirm = vi.spyOn(window, 'confirm')
  onTestFinished(() => confirm.mockRestore())
  await user.click(screen.getByRole('button', { name: 'Edit text' }))

  expect(screen.getByLabelText('Recipe text')).toHaveValue('Leek soup')
  expect(screen.queryByRole('heading', { name: 'Review import' })).not.toBeInTheDocument()
  // An untouched review holds nothing to lose.
  expect(confirm).not.toHaveBeenCalled()
})

it('asks before dropping edits made in the review', async () => {
  server.use(http.post('/api/imports/text', () => HttpResponse.json(draft)))
  const user = await readRecipe('Leek soup')
  await user.type(await screen.findByLabelText('Name'), ' for two')
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false)
  onTestFinished(() => confirm.mockRestore())

  await user.click(screen.getByRole('button', { name: 'Edit text' }))
  expect(confirm).toHaveBeenCalledWith('Discard unsaved changes?')
  expect(screen.getByLabelText('Name')).toHaveValue('Leek soup for two')

  // A header link asks the same way.
  await user.click(screen.getByRole('link', { name: 'Recipes' }))
  expect(confirm).toHaveBeenCalledTimes(2)
  expect(screen.getByLabelText('Name')).toHaveValue('Leek soup for two')

  confirm.mockReturnValue(true)
  await user.click(screen.getByRole('button', { name: 'Edit text' }))
  expect(screen.getByLabelText('Recipe text')).toHaveValue('Leek soup')
})

it('reads photos of the pages in order and goes back to them', async () => {
  let sent: unknown
  server.use(
    http.post('/api/imports/photos', async ({ request }) => {
      sent = await request.json()
      return HttpResponse.json(draft)
    }),
  )
  const user = userEvent.setup()
  renderWithProviders(<App />, { route: '/recipes/import' })
  await user.upload(await screen.findByLabelText(/Or photos of the pages/), [photo('p1.jpg'), photo('p2.jpg')])
  expect(await screen.findByRole('img', { name: 'Page 2' })).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Read photos' }))

  await screen.findByRole('heading', { name: 'Review import' })
  expect(sent).toEqual({ photos: ['jpeg:p1.jpg', 'jpeg:p2.jpg'] })
  const source = screen.getByRole('complementary')
  expect(within(source).getByRole('img', { name: 'Page 1' })).toHaveAttribute('src', 'data:image/jpeg;base64,jpeg:p1.jpg')

  await user.click(screen.getByRole('button', { name: 'Change photos' }))
  expect(screen.getAllByRole('img').map((img) => img.getAttribute('alt'))).toEqual(['Page 1', 'Page 2'])
  await user.click(screen.getByRole('button', { name: 'Clear photos' }))
  expect(screen.queryByRole('img')).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Read photos' })).toBeDisabled()
})

it('takes at most four photos', async () => {
  const user = userEvent.setup()
  renderWithProviders(<App />, { route: '/recipes/import' })
  const input = await screen.findByLabelText(/Or photos of the pages/)
  await user.upload(input, [photo('1.jpg'), photo('2.jpg'), photo('3.jpg')])
  await screen.findByRole('img', { name: 'Page 3' })
  await user.upload(input, [photo('4.jpg'), photo('5.jpg')])

  expect(await screen.findByText('One recipe takes up to 4 photos.')).toBeInTheDocument()
  expect(screen.getAllByRole('img')).toHaveLength(3)
})

it('keeps the photos that open and names the one that does not', async () => {
  const user = userEvent.setup()
  renderWithProviders(<App />, { route: '/recipes/import' })
  await user.upload(await screen.findByLabelText(/Or photos of the pages/), [photo('p1.jpg'), photo('bad.heic'), photo('p3.jpg')])

  expect(await screen.findByText('Couldn’t open bad.heic. Try a JPEG or PNG.')).toBeInTheDocument()
  expect(screen.getAllByRole('img').map((img) => img.getAttribute('src'))).toEqual([
    'data:image/jpeg;base64,jpeg:p1.jpg',
    'data:image/jpeg;base64,jpeg:p3.jpg',
  ])
  await user.click(screen.getByRole('button', { name: 'Clear photos' }))
  expect(screen.queryByText(/Couldn’t open/)).not.toBeInTheDocument()
})

it('reads a recipe from a link and goes back to it', async () => {
  let sent: unknown
  server.use(
    http.post('/api/imports/url', async ({ request }) => {
      sent = await request.json()
      return HttpResponse.json(draft)
    }),
  )
  const user = userEvent.setup()
  renderWithProviders(<App />, { route: '/recipes/import' })
  await user.type(await screen.findByLabelText('Or a link to the recipe'), '  https://example.com/soup ')
  await user.click(screen.getByRole('button', { name: 'Read link' }))

  await screen.findByRole('heading', { name: 'Review import' })
  expect(sent).toEqual({ url: 'https://example.com/soup' })
  expect(within(screen.getByRole('complementary')).getByRole('link', { name: 'https://example.com/soup' })).toHaveAttribute(
    'href',
    'https://example.com/soup',
  )
  expect(screen.getByLabelText('Source URL')).toHaveValue('https://example.com/soup')

  await user.click(screen.getByRole('button', { name: 'Edit link' }))
  expect(screen.getByLabelText('Or a link to the recipe')).toHaveValue('https://example.com/soup')
})

it('normalizes the prefilled source URL, and leaves it empty when too long to save', async () => {
  server.use(http.post('/api/imports/url', () => HttpResponse.json(draft)))
  const user = userEvent.setup()
  renderWithProviders(<App />, { route: '/recipes/import' })
  await user.type(await screen.findByLabelText('Or a link to the recipe'), 'HTTPS://Example.com/leek soup')
  await user.click(screen.getByRole('button', { name: 'Read link' }))

  await screen.findByRole('heading', { name: 'Review import' })
  expect(screen.getByLabelText('Source URL')).toHaveValue('https://example.com/leek%20soup')

  // 700 spaces become 2100 characters of %20, past SourceUrl's 2048.
  await user.click(screen.getByRole('button', { name: 'Edit link' }))
  const link = screen.getByLabelText('Or a link to the recipe')
  await user.clear(link)
  await user.click(link)
  await user.paste(`https://example.com/${' '.repeat(700)}soup`)
  await user.click(screen.getByRole('button', { name: 'Read link' }))
  await screen.findByRole('heading', { name: 'Review import' })
  expect(screen.getByLabelText('Source URL')).toHaveValue('')
})

it('says why a link could not be read', async () => {
  const detail = "Couldn't open that page: the site answered 403. Try pasting the recipe text."
  server.use(http.post('/api/imports/url', () => HttpResponse.json({ detail }, { status: 422 })))
  const user = userEvent.setup()
  renderWithProviders(<App />, { route: '/recipes/import' })
  await user.type(await screen.findByLabelText('Or a link to the recipe'), 'https://example.com/soup')
  await user.click(screen.getByRole('button', { name: 'Read link' }))

  expect(await screen.findByText(detail)).toBeInTheDocument()
})

/** Stubs the save, which lands on recipe 7, and returns what it was sent once it has landed. */
function stubSave() {
  const saved: RecipeCreate[] = []
  const landed = async () => {
    // Waiting for the landing keeps its request from leaking into the next test.
    await screen.findByText(/Couldn.t load this recipe/)
    return saved
  }
  server.use(
    http.post('/api/recipes/', async ({ request }) => {
      saved.push((await request.json()) as RecipeCreate)
      return HttpResponse.json({ id: 7 }, { status: 201 })
    }),
    http.get('/api/recipes/7', () => HttpResponse.json({ detail: 'not under test' }, { status: 404 })),
  )
  return landed
}

// No ingredients, so saving creates no lookups.
const plain: RecipeImport = { ...draft, ingredients: [] }

it("starts a link's review with the page's picture, which can be dropped", async () => {
  server.use(http.post('/api/imports/url', () => HttpResponse.json({ ...plain, image: 'soup' })))
  const saved = stubSave()
  const user = userEvent.setup()
  renderWithProviders(<App />, { route: '/recipes/import' })
  await user.type(await screen.findByLabelText('Or a link to the recipe'), 'https://example.com/soup')
  await user.click(screen.getByRole('button', { name: 'Read link' }))

  expect(await screen.findByRole('img', { name: 'Recipe photo' })).toHaveAttribute('src', 'data:image/jpeg;base64,full:soup')
  await user.click(screen.getByRole('button', { name: 'Remove photo' }))
  expect(screen.queryByRole('img', { name: 'Recipe photo' })).not.toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Save recipe' }))
  expect((await saved())[0].image).toBeNull()
})

it("saves the page's picture as the recipe image", async () => {
  server.use(http.post('/api/imports/url', () => HttpResponse.json({ ...plain, image: 'soup' })))
  const saved = stubSave()
  const user = userEvent.setup()
  renderWithProviders(<App />, { route: '/recipes/import' })
  await user.type(await screen.findByLabelText('Or a link to the recipe'), 'https://example.com/soup')
  await user.click(screen.getByRole('button', { name: 'Read link' }))
  await screen.findByRole('img', { name: 'Recipe photo' })
  await user.click(screen.getByRole('button', { name: 'Save recipe' }))
  expect((await saved())[0].image).toEqual({ full: 'full:soup', thumb: 'thumb:soup' })
})

it("reviews a link without a picture when the browser can't decode it", async () => {
  server.use(http.post('/api/imports/url', () => HttpResponse.json({ ...plain, image: 'bad' })))
  const user = userEvent.setup()
  renderWithProviders(<App />, { route: '/recipes/import' })
  await user.type(await screen.findByLabelText('Or a link to the recipe'), 'https://example.com/soup')
  await user.click(screen.getByRole('button', { name: 'Read link' }))

  await screen.findByRole('heading', { name: 'Review import' })
  expect(screen.getByText('No photo yet.')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Use page/ })).not.toBeInTheDocument()
})

it('can use one of the page photos as the recipe image, or none', async () => {
  server.use(http.post('/api/imports/photos', () => HttpResponse.json(plain)))
  const saved = stubSave()
  const user = userEvent.setup()
  renderWithProviders(<App />, { route: '/recipes/import' })
  await user.upload(await screen.findByLabelText(/Or photos of the pages/), [photo('p1.jpg'), photo('p2.jpg')])
  await screen.findByRole('img', { name: 'Page 2' })
  await user.click(screen.getByRole('button', { name: 'Read photos' }))

  await screen.findByRole('heading', { name: 'Review import' })
  // None until one is picked: the pages are rarely a picture of the dish.
  expect(screen.getByText('No photo yet.')).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Use page 2' }))
  expect(await screen.findByRole('img', { name: 'Recipe photo' })).toBeInTheDocument()
  await user.click(screen.getByRole('button', { name: 'Save recipe' }))
  expect((await saved())[0].image).toEqual({ full: 'full:jpeg:p2.jpg', thumb: 'thumb:jpeg:p2.jpg' })
})

describe('the "Always match" box', () => {
  const line = {
    ...{ amount_numerator: 2, amount_denominator: 1, measurement: 'T', ingredient: 'scallion', preparation: 'chopped finely', group: null, note: null },
    ...{ ingredient_id: null, measurement_id: null, preparation_id: null },
  }
  const box = (name: string) => screen.queryByRole('checkbox', { name: `Always match “${name}” to this` })

  async function review(imported: Partial<RecipeImport> = {}) {
    const saved: RecipeCreate[] = []
    server.use(
      http.get('/api/ingredients/', () => HttpResponse.json([{ id: 1, name: 'green onion', aliases: [] }])),
      http.get('/api/measurements/', () => HttpResponse.json([{ id: 2, name: 'tablespoon', aliases: [] }])),
      http.get('/api/preparations/', () => HttpResponse.json([{ id: 3, name: 'chopped', aliases: [] }])),
      http.get('/api/authors/', () => HttpResponse.json([{ id: 4, name: 'Melissa Clark', aliases: [] }])),
      http.post('/api/imports/text', () => HttpResponse.json({ ...draft, ingredients: [line], ...imported })),
      http.post('/api/recipes/', async ({ request }) => {
        saved.push((await request.json()) as RecipeCreate)
        return HttpResponse.json({ id: 7 }, { status: 201 })
      }),
      http.get('/api/recipes/7', () => HttpResponse.json({ detail: 'not under test' }, { status: 404 })),
    )
    const user = await readRecipe()
    await screen.findByRole('heading', { name: 'Review import' })
    // Settle the measurement and preparation, which have no box: "T" is one letter, and None and Don't add pick nothing.
    await choose(user, screen.getByLabelText('Measurement'), 'tablespoon')
    expect(box('T')).not.toBeInTheDocument()
    await user.click(within(screen.getByText(/New: “chopped finely”/)).getByRole('button', { name: 'Don’t add' }))
    expect(box('chopped finely')).not.toBeInTheDocument()
    await user.click(screen.getByLabelText('Preparation'))
    await user.click(await screen.findByRole('option', { name: 'None' }))
    expect(box('chopped finely')).not.toBeInTheDocument()
    return { user, saved }
  }

  async function save(user: UserEvent, saved: RecipeCreate[]) {
    await user.click(screen.getByRole('button', { name: 'Save recipe' }))
    await waitFor(() => expect(saved).toHaveLength(1))
    expect(await screen.findByText(/Couldn.t load this recipe/)).toBeInTheDocument()
    return saved[0]
  }

  it('saves a ticked name as an alias of the row picked for it', async () => {
    const { user, saved } = await review()

    expect(box('scallion')).not.toBeInTheDocument() // still pending
    await choose(user, screen.getByLabelText('Ingredient'), 'green', 'green onion')
    expect(box('scallion')).not.toBeChecked()
    await user.click(box('scallion')!)

    const body = await save(user, saved)
    expect(body.recipe_ingredients).toMatchObject([{ ingredient_id: 1, measurement_id: 2, preparation_id: null, aliases: { ingredient: 'scallion' } }])
  })

  it('saves no alias when left unticked, or unticked by another pick', async () => {
    const { user, saved } = await review()

    await choose(user, screen.getByLabelText('Ingredient'), 'green', 'green onion')
    await user.click(box('scallion')!)
    await choose(user, screen.getByLabelText('Ingredient'), 'green', 'green onion')
    expect(box('scallion')).not.toBeChecked()

    const body = await save(user, saved)
    expect(body.recipe_ingredients[0].aliases).toEqual({})
  })

  it('saves an author picked in place of the imported one', async () => {
    const { user, saved } = await review({ author: 'Melissa A. Clark' })

    await choose(user, screen.getByLabelText('Ingredient'), 'green', 'green onion')
    await choose(user, screen.getByLabelText('Author'), 'Melissa', 'Melissa Clark')
    await user.click(box('Melissa A. Clark')!)

    const body = await save(user, saved)
    expect(body).toMatchObject({ author_id: 4, author_alias: 'Melissa A. Clark' })
  })
})
