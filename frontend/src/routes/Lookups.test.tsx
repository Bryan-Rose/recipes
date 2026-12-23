import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { http, HttpResponse } from 'msw'
import { describe, expect, it, onTestFinished, vi } from 'vitest'

import App from '../App'
import type { Cookbook, Recipe, RecipeSummary } from '../api/types'
import { choose } from '../test/combobox'
import { renderWithProviders } from '../test/render'
import { server, signedIn } from '../test/server'

const julia = { id: 1, name: 'Julia Child', aliases: [] }
const jacques = { id: 2, name: 'Jacques Pépin', aliases: [] }
const mastering: Cookbook = { id: 5, name: 'Mastering', created_at: '2026-01-01T00:00:00', author: julia, recipe_count: 3, image: null }
const empty: Cookbook = { ...mastering, id: 6, name: 'Empty Book', recipe_count: 0 }

// jsdom has no canvas; a photo "converts" to its file name.
vi.mock('../components/photos', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../components/photos')>()),
  toImageUpload: async (file: File) => ({ full: `full-${file.name}`, thumb: `thumb-${file.name}` }),
}))

function mockConfirm(answer: boolean) {
  const spy = vi.spyOn(window, 'confirm').mockReturnValue(answer)
  onTestFinished(() => spy.mockRestore())
  return spy
}

function show(route: string) {
  signedIn()
  renderWithProviders(<App />, { route })
}

describe('lookups', () => {
  it('is linked from the header and opens on ingredients', async () => {
    server.use(http.get('/api/ingredients/', () => HttpResponse.json([{ id: 1, name: 'flour', aliases: [] }])))
    const user = userEvent.setup()
    show('/')

    await user.click(await screen.findByRole('link', { name: 'Lookups' }))

    expect(await screen.findByRole('listitem', { name: 'flour' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Ingredients' })).toHaveAttribute('aria-current', 'page')
  })

  it('renames a row', async () => {
    let patched: unknown
    server.use(
      http.get('/api/measurements/', () => HttpResponse.json([{ id: 3, name: 'tbps', aliases: [] }])),
      http.patch('/api/measurements/3', async ({ request }) => {
        patched = await request.json()
        return HttpResponse.json({ id: 3, name: 'tbsp', aliases: [] })
      }),
    )
    const user = userEvent.setup()
    show('/lookups/measurements')

    const row = within(await screen.findByRole('listitem', { name: 'tbps' }))
    await user.click(row.getByRole('button', { name: 'Edit' }))
    await user.clear(row.getByLabelText('Name'))
    await user.type(row.getByLabelText('Name'), ' tbsp ')
    await user.click(row.getByRole('button', { name: 'Save' }))

    await expect.poll(() => patched).toEqual({ name: 'tbsp' })
    // The editor closes once the save's refetch settles, which can trail the PATCH.
    await waitFor(() => expect(row.queryByLabelText('Name')).not.toBeInTheDocument())
  })

  it('lists aliases and removes one after asking', async () => {
    const asked = mockConfirm(true)
    let removed = false
    const scallion = { id: 7, name: 'scallion' }
    server.use(
      http.get('/api/ingredients/', () =>
        HttpResponse.json([{ id: 1, name: 'green onion', aliases: removed ? [] : [scallion, { id: 8, name: 'spring onion' }] }]),
      ),
      http.delete('/api/ingredients/1/aliases/7', () => {
        removed = true
        return new HttpResponse(null, { status: 204 })
      }),
    )
    const user = userEvent.setup()
    show('/lookups/ingredients')

    const aliases = within(await screen.findByRole('list', { name: 'Aliases of green onion' }))
    expect(aliases.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['scallion×', 'spring onion×'])
    await user.click(aliases.getByRole('button', { name: 'Remove alias “scallion”' }))

    expect(asked).toHaveBeenCalledWith('Stop matching “scallion” to “green onion”? Recipes keep what they use.')
    await waitFor(() => expect(screen.queryByRole('list', { name: 'Aliases of green onion' })).not.toBeInTheDocument())
  })

  it('searches names and aliases, ignoring case and accents, and shows how much each row is used', async () => {
    server.use(
      http.get('/api/ingredients/', () =>
        HttpResponse.json([
          { id: 1, name: 'green onion', aliases: [{ id: 9, name: 'scallion' }], recipe_count: 11 },
          { id: 2, name: 'jalapeño', aliases: [], recipe_count: 0 },
          { id: 3, name: 'potato', aliases: [], recipe_count: 1 },
          { id: 4, name: 'sweet potato', aliases: [], recipe_count: 2 },
        ]),
      ),
    )
    const user = userEvent.setup()
    show('/lookups/ingredients')
    const search = await screen.findByRole('textbox', { name: 'Search ingredients' })
    const names = () => within(screen.getByRole('list', { name: 'Ingredients' })).getAllByRole('listitem').map((row) => row.getAttribute('aria-label')).filter(Boolean)

    expect(within(screen.getByRole('listitem', { name: 'green onion' })).getByText(/11 recipes/)).toBeInTheDocument()
    expect(within(screen.getByRole('listitem', { name: 'potato' })).getByText(/1 recipe$/)).toBeInTheDocument()
    for (const [text, found] of [['pot', ['potato', 'sweet potato']], ['SCAL', ['green onion']], ['Jalapen', ['jalapeño']]] as const) {
      await user.clear(search)
      await user.type(search, text)
      expect(names()).toEqual(found)
    }
    await user.type(search, 'zzz')
    expect(screen.getByText('No ingredients match “Jalapenzzz”.')).toBeInTheDocument()
  })

  it("shows an author's cookbooks too", async () => {
    server.use(http.get('/api/authors/', () => HttpResponse.json([{ ...julia, recipe_count: 102, cookbook_count: 1 }])))
    show('/lookups/authors')
    expect(within(await screen.findByRole('listitem', { name: 'Julia Child' })).getByText(/102 recipes · 1 cookbook$/)).toBeInTheDocument()
  })

  async function editName(from: string, to: string) {
    const user = userEvent.setup()
    show('/lookups/measurements')
    const row = within(await screen.findByRole('listitem', { name: from }))
    await user.click(row.getByRole('button', { name: 'Edit' }))
    await user.clear(row.getByLabelText('Name'))
    await user.type(row.getByLabelText('Name'), to)
    return { user, row }
  }

  it.each([
    [true, { name: 'tablespoon', keep_old_name: true }],
    [false, { name: 'tablespoon' }],
  ])('offers to always match the old name on a rename (ticked: %s)', async (ticked, body) => {
    let patched: unknown
    server.use(
      http.get('/api/measurements/', () => HttpResponse.json([{ id: 3, name: 'soup spoon', aliases: [] }])),
      http.patch('/api/measurements/3', async ({ request }) => {
        patched = await request.json()
        return HttpResponse.json({ id: 3, name: 'tablespoon', aliases: [] })
      }),
    )
    const { user, row } = await editName('soup spoon', 'tablespoon')
    const box = row.getByRole('checkbox', { name: 'Always match “soup spoon” to this' })
    expect(box).not.toBeChecked()
    if (ticked) await user.click(box)
    await user.click(row.getByRole('button', { name: 'Save' }))
    await expect.poll(() => patched).toEqual(body)
  })

  it.each([
    ['T', 'tablespoon'],
    ['Tablespoons', 'tablespoon'],
  ])('does not offer it from %s to %s', async (from, to) => {
    server.use(http.get('/api/measurements/', () => HttpResponse.json([{ id: 3, name: from, aliases: [] }])))
    const { row } = await editName(from, to)
    expect(row.queryByRole('checkbox')).not.toBeInTheDocument()
  })

  it('explains an old name another row still matches', async () => {
    server.use(
      http.get('/api/measurements/', () => HttpResponse.json([{ id: 3, name: 'soup spoon', aliases: [] }])),
      http.patch('/api/measurements/3', () => HttpResponse.json({ detail: 'That name already matches an alias or row' }, { status: 409 })),
    )
    const { user, row } = await editName('soup spoon', 'tablespoon')
    await user.click(row.getByRole('checkbox'))
    await user.click(row.getByRole('button', { name: 'Save' }))
    expect(await row.findByText(/^Another row already matches the old or the new name/)).toBeInTheDocument()
  })

  it('lists the rows marked not the same, and removes one', async () => {
    let removed = false
    server.use(
      http.get('/api/ingredients/', () =>
        HttpResponse.json([{ id: 1, name: 'scallion', aliases: [], not_duplicates: removed ? [] : [{ id: 2, name: 'shallot' }] }]),
      ),
      http.delete('/api/ingredients/1/not-duplicates/2', () => {
        removed = true
        return new HttpResponse(null, { status: 204 })
      }),
    )
    const user = userEvent.setup()
    show('/lookups/ingredients')

    await user.click(await screen.findByRole('button', { name: 'Allow “shallot” as a duplicate again' }))

    await waitFor(() => expect(screen.queryByRole('list', { name: 'Not the same as scallion' })).not.toBeInTheDocument())
  })

  it('finds the merge target by typing', async () => {
    mockConfirm(true)
    let merged = false
    server.use(
      http.get('/api/ingredients/', () => HttpResponse.json(['green onion', 'leek', 'scallion'].map((name, id) => ({ id: id + 1, name, aliases: [] })))),
      http.post('/api/ingredients/3/merge/1', () => {
        merged = true
        return HttpResponse.json({ id: 1, name: 'green onion', aliases: [] })
      }),
    )
    const user = userEvent.setup()
    show('/lookups/ingredients')
    const row = within(await screen.findByRole('listitem', { name: 'scallion' }))
    await user.click(row.getByRole('button', { name: 'Edit' }))
    await user.type(row.getByLabelText('Merge into'), 'green on')
    await user.click(row.getByRole('option', { name: 'green onion' }))
    await user.click(row.getByRole('button', { name: 'Merge' }))
    await expect.poll(() => merged).toBe(true)
  })

  it('merges a duplicate into the row picked, after asking', async () => {
    const asked = mockConfirm(true)
    let merged = false
    server.use(
      http.get('/api/ingredients/', () =>
        HttpResponse.json(merged ? [{ id: 1, name: 'onion', aliases: [] }] : [{ id: 1, name: 'onion', aliases: [] }, { id: 2, name: 'onions', aliases: [] }]),
      ),
      http.post('/api/ingredients/2/merge/1', () => {
        merged = true
        return HttpResponse.json({ id: 1, name: 'onion', aliases: [] })
      }),
    )
    const user = userEvent.setup()
    show('/lookups/ingredients')

    const row = within(await screen.findByRole('listitem', { name: 'onions' }))
    await user.click(row.getByRole('button', { name: 'Edit' }))
    expect(row.getByRole('button', { name: 'Merge' })).toBeDisabled()
    await user.click(row.getByLabelText('Merge into'))
    expect(row.getAllByRole('option').map((option) => option.textContent)).toEqual(['onion'])
    await choose(user, row.getByLabelText('Merge into'), 'onion')
    await user.click(row.getByRole('button', { name: 'Merge' }))

    expect(asked).toHaveBeenCalledWith(expect.stringContaining('Merge “onions” into “onion”?'))
    await waitFor(() => expect(screen.queryByRole('listitem', { name: 'onions' })).not.toBeInTheDocument())
    expect(screen.getByRole('listitem', { name: 'onion' })).toBeInTheDocument()
  })

  it('merges nothing when the question is cancelled', async () => {
    mockConfirm(false)
    server.use(http.get('/api/ingredients/', () => HttpResponse.json([{ id: 1, name: 'onion', aliases: [] }, { id: 2, name: 'onions', aliases: [] }])))
    const user = userEvent.setup()
    show('/lookups/ingredients')

    const row = within(await screen.findByRole('listitem', { name: 'onions' }))
    await user.click(row.getByRole('button', { name: 'Edit' }))
    await choose(user, row.getByLabelText('Merge into'), 'onion')
    // No merge handler: a request would fail the test as unmocked.
    await user.click(row.getByRole('button', { name: 'Merge' }))
    expect(screen.getByRole('listitem', { name: 'onions' })).toBeInTheDocument()
  })

  it('explains an author merge refused over a cookbook name', async () => {
    mockConfirm(true)
    server.use(
      http.get('/api/authors/', () => HttpResponse.json([julia, jacques])),
      http.post('/api/authors/2/merge/1', () => HttpResponse.json({ detail: 'Already exists' }, { status: 409 })),
    )
    const user = userEvent.setup()
    show('/lookups/authors')

    const row = within(await screen.findByRole('listitem', { name: 'Jacques Pépin' }))
    await user.click(row.getByRole('button', { name: 'Edit' }))
    await choose(user, row.getByLabelText('Merge into'), 'Julia Child')
    await user.click(row.getByRole('button', { name: 'Merge' }))

    expect(await row.findByText('Both have a cookbook with the same name. Rename one of them first.')).toBeInTheDocument()
  })

  it("keeps the API's text for any other merge conflict", async () => {
    mockConfirm(true)
    const detail = "Still in use, or refers to something that doesn't exist"
    server.use(
      http.get('/api/ingredients/', () => HttpResponse.json([{ id: 1, name: 'onion', aliases: [] }, { id: 2, name: 'onions', aliases: [] }])),
      http.post('/api/ingredients/2/merge/1', () => HttpResponse.json({ detail }, { status: 409 })),
    )
    const user = userEvent.setup()
    show('/lookups/ingredients')

    const row = within(await screen.findByRole('listitem', { name: 'onions' }))
    await user.click(row.getByRole('button', { name: 'Edit' }))
    await choose(user, row.getByLabelText('Merge into'), 'onion')
    await user.click(row.getByRole('button', { name: 'Merge' }))

    expect(await row.findByText(detail)).toBeInTheDocument()
    expect(row.queryByText(/same name/)).not.toBeInTheDocument()
  })

  it('offers no merge for the only row', async () => {
    server.use(http.get('/api/tags/', () => HttpResponse.json([{ id: 1, name: 'quick', aliases: [] }])))
    const user = userEvent.setup()
    show('/lookups/tags')

    const row = within(await screen.findByRole('listitem', { name: 'quick' }))
    await user.click(row.getByRole('button', { name: 'Edit' }))
    expect(row.queryByLabelText('Merge into')).not.toBeInTheDocument()
  })

  it('explains a duplicate name', async () => {
    server.use(
      http.get('/api/authors/', () => HttpResponse.json([julia, jacques])),
      http.patch('/api/authors/2', () => HttpResponse.json({ detail: 'Already exists' }, { status: 409 })),
    )
    const user = userEvent.setup()
    show('/lookups/authors')

    const row = within(await screen.findByRole('listitem', { name: jacques.name }))
    await user.click(row.getByRole('button', { name: 'Edit' }))
    await user.clear(row.getByLabelText('Name'))
    await user.type(row.getByLabelText('Name'), julia.name)
    await user.click(row.getByRole('button', { name: 'Save' }))

    expect(await row.findByText('Another one is already called “Julia Child”.')).toBeInTheDocument()
  })

  it('explains why a row in use cannot be deleted', async () => {
    mockConfirm(true)
    server.use(
      http.get('/api/authors/', () => HttpResponse.json([julia])),
      http.delete('/api/authors/1', () =>
        HttpResponse.json({ detail: "Still in use, or refers to something that doesn't exist" }, { status: 409 }),
      ),
    )
    const user = userEvent.setup()
    show('/lookups/authors')

    const row = within(await screen.findByRole('listitem', { name: julia.name }))
    await user.click(row.getByRole('button', { name: 'Delete' }))

    expect(await row.findByText('It’s still used by a cookbook, so it can’t be deleted.')).toBeInTheDocument()
  })

  it('warns that deleting a tag removes it from recipes', async () => {
    const confirm = mockConfirm(true)
    let deleted = false
    server.use(
      http.get('/api/tags/', () => HttpResponse.json(deleted ? [] : [{ id: 4, name: 'weeknight', aliases: [] }])),
      http.delete('/api/tags/4', () => {
        deleted = true
        return new HttpResponse(null, { status: 204 })
      }),
    )
    const user = userEvent.setup()
    show('/lookups/tags')

    await user.click(within(await screen.findByRole('listitem', { name: 'weeknight' })).getByRole('button', { name: 'Delete' }))

    expect(confirm).toHaveBeenCalledWith(
      'Delete “weeknight”? It will be removed from every recipe that has it. This cannot be undone.',
    )
    expect(await screen.findByText('No tags yet.')).toBeInTheDocument()
  })

  it('names the recipes a cookbook delete affects, and cancelling keeps it', async () => {
    const confirm = mockConfirm(false)
    let deletes = 0
    server.use(
      http.get('/api/cookbooks/', () => HttpResponse.json([mastering, empty])),
      http.get('/api/authors/', () => HttpResponse.json([julia])),
      http.delete('/api/cookbooks/:id', () => {
        deletes++
        return new HttpResponse(null, { status: 204 })
      }),
    )
    const user = userEvent.setup()
    show('/lookups/cookbooks')

    const row = within(await screen.findByRole('listitem', { name: 'Mastering' }))
    expect(row.getByText(/Julia Child · 3 recipes/)).toBeInTheDocument()
    await user.click(row.getByRole('button', { name: 'Delete' }))
    expect(confirm).toHaveBeenLastCalledWith(
      '3 recipes use “Mastering”. They’ll keep their content but lose this cookbook and their page numbers. Delete anyway?',
    )

    await user.click(within(screen.getByRole('listitem', { name: 'Empty Book' })).getByRole('button', { name: 'Delete' }))
    expect(confirm).toHaveBeenLastCalledWith('Delete “Empty Book”? This cannot be undone.')
    expect(deletes).toBe(0)
  })

  it('renames a cookbook and changes its author', async () => {
    let patched: unknown
    server.use(
      http.get('/api/cookbooks/', () => HttpResponse.json([mastering])),
      http.get('/api/authors/', () => HttpResponse.json([julia, jacques])),
      http.patch('/api/cookbooks/5', async ({ request }) => {
        patched = await request.json()
        return HttpResponse.json(mastering)
      }),
    )
    const user = userEvent.setup()
    show('/lookups/cookbooks')

    const row = within(await screen.findByRole('listitem', { name: 'Mastering' }))
    await user.click(row.getByRole('button', { name: 'Edit' }))
    await user.type(row.getByLabelText('Name'), ' Vol. 1')
    await choose(user, row.getByLabelText('Author'), jacques.name)
    await user.click(row.getByRole('button', { name: 'Save' }))

    await expect.poll(() => patched).toEqual({ name: 'Mastering Vol. 1', author_id: jacques.id })
  })

  it('uploads, shows and removes a cookbook cover', async () => {
    const cover = 'c'.repeat(32)
    let current: Cookbook = mastering
    let sent: unknown
    server.use(
      http.get('/api/cookbooks/', () => HttpResponse.json([current])),
      http.get('/api/authors/', () => HttpResponse.json([julia])),
      http.put('/api/cookbooks/5/image', async ({ request }) => {
        sent = await request.json()
        current = { ...mastering, image: cover }
        return HttpResponse.json(current)
      }),
      http.delete('/api/cookbooks/5/image', () => {
        current = mastering
        return new HttpResponse(null, { status: 204 })
      }),
    )
    const user = userEvent.setup()
    show('/lookups/cookbooks')

    const row = within(await screen.findByRole('listitem', { name: 'Mastering' }))
    await user.click(row.getByRole('button', { name: 'Edit' }))
    await user.upload(row.getByLabelText('Add a photo'), new File(['x'], 'book.jpg', { type: 'image/jpeg' }))

    expect(await row.findByRole('img', { name: 'Cookbook cover' })).toHaveAttribute('src', `/api/images/${cover}.jpg`)
    expect(sent).toEqual({ full: 'full-book.jpg', thumb: 'thumb-book.jpg' })
    await user.click(row.getByRole('button', { name: 'Remove photo' }))
    expect(await row.findByText('No photo yet.')).toBeInTheDocument()
  })

  it('refreshes a cached recipe count after a recipe is deleted', async () => {
    mockConfirm(true)
    const recipe: Recipe = {
      id: 7,
      name: 'Boeuf',
      created_user_id: 1,
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-01-01T00:00:00Z',
      steps: [],
      requirements: [],
      tags: [],
      recipe_ingredients: [],
      cookbook_id: mastering.id,
      cookbook: mastering,
    }
    const summary: RecipeSummary = {
      ...recipe,
      cookbook_id: mastering.id,
      cookbook_page: null,
      author_id: null,
      active_cook_time: null,
      inactive_cook_time: null,
      cookbook: mastering,
      ingredient_names: [],
      step_count: 0,
      image: null,
    }
    let count = 1
    server.use(
      http.get('/api/cookbooks/', () => HttpResponse.json([{ ...mastering, recipe_count: count }])),
      http.get('/api/authors/', () => HttpResponse.json([julia])),
      http.get('/api/recipes/', () => HttpResponse.json(count ? [summary] : [])),
      http.get('/api/recipes/7', () => HttpResponse.json(recipe)),
      http.get('/api/ingredients/', () => HttpResponse.json([])),
      http.delete('/api/recipes/7', () => {
        count = 0
        return new HttpResponse(null, { status: 204 })
      }),
    )
    const user = userEvent.setup()
    show('/lookups/cookbooks')
    expect(await screen.findByText(/1 recipe$/)).toBeInTheDocument()

    await user.click(screen.getByRole('link', { name: 'Recipes' }))
    await user.click(await screen.findByRole('link', { name: /Boeuf/ }))
    await user.click(await screen.findByRole('button', { name: 'Delete' }))
    await user.click(await screen.findByRole('link', { name: 'Lookups' }))
    await user.click(within(await screen.findByRole('navigation', { name: 'Lookup types' })).getByRole('link', { name: 'Cookbooks' }))

    expect(await screen.findByText(/0 recipes$/)).toBeInTheDocument()
  })

  it('adds a cookbook by an existing author', async () => {
    let posted: unknown
    server.use(
      http.get('/api/cookbooks/', () => HttpResponse.json(posted ? [mastering] : [])),
      http.get('/api/authors/', () => HttpResponse.json([julia, jacques])),
      http.post('/api/cookbooks/', async ({ request }) => {
        posted = await request.json()
        return HttpResponse.json(mastering, { status: 201 })
      }),
    )
    const user = userEvent.setup()
    show('/lookups/cookbooks')

    const form = within(await screen.findByRole('form', { name: 'Add a cookbook' }))
    await user.type(form.getByLabelText('Name'), ' Mastering ')
    expect(form.getByRole('button', { name: 'Add cookbook' })).toBeDisabled() // no author yet
    await choose(user, form.getByLabelText('Author'), julia.name)
    await user.click(form.getByRole('button', { name: 'Add cookbook' }))

    await expect.poll(() => posted).toEqual({ name: 'Mastering', author_id: julia.id })
    expect(await screen.findByRole('listitem', { name: 'Mastering' })).toBeInTheDocument()
    await waitFor(() => expect(form.getByLabelText('Name')).toHaveValue(''))
  })

  it('adds a cookbook by a new author', async () => {
    const newAuthor = { id: 9, name: 'Madhur Jaffrey', aliases: [] }
    let created = false
    let posted: unknown
    server.use(
      http.get('/api/cookbooks/', () => HttpResponse.json([])),
      http.get('/api/authors/', () => HttpResponse.json(created ? [julia, newAuthor] : [julia])),
      http.post('/api/authors/', () => {
        created = true
        return HttpResponse.json(newAuthor, { status: 201 })
      }),
      http.post('/api/cookbooks/', async ({ request }) => {
        posted = await request.json()
        return HttpResponse.json({ ...mastering, name: 'Indian Cookery', author: newAuthor }, { status: 201 })
      }),
    )
    const user = userEvent.setup()
    show('/lookups/cookbooks')

    const form = within(await screen.findByRole('form', { name: 'Add a cookbook' }))
    await user.type(form.getByLabelText('Name'), 'Indian Cookery')
    await user.type(form.getByLabelText('Author'), `${newAuthor.name}{Enter}`)
    await waitFor(() => expect(form.getByLabelText('Author')).toHaveValue(newAuthor.name))
    await user.click(form.getByRole('button', { name: 'Add cookbook' }))

    await expect.poll(() => posted).toEqual({ name: 'Indian Cookery', author_id: newAuthor.id })
  })

  it('explains a cookbook name the author already has', async () => {
    server.use(
      http.get('/api/cookbooks/', () => HttpResponse.json([mastering])),
      http.get('/api/authors/', () => HttpResponse.json([julia])),
      http.post('/api/cookbooks/', () => HttpResponse.json({ detail: 'Already exists' }, { status: 409 })),
    )
    const user = userEvent.setup()
    show('/lookups/cookbooks')

    const form = within(await screen.findByRole('form', { name: 'Add a cookbook' }))
    await user.type(form.getByLabelText('Name'), 'Mastering')
    await choose(user, form.getByLabelText('Author'), julia.name)
    await user.click(form.getByRole('button', { name: 'Add cookbook' }))

    expect(await form.findByText('That author already has a cookbook with this name.')).toBeInTheDocument()
  })

  it('keeps the API text for a cookbook whose author is gone', async () => {
    const detail = "Still in use, or refers to something that doesn't exist"
    server.use(
      http.get('/api/cookbooks/', () => HttpResponse.json([])),
      http.get('/api/authors/', () => HttpResponse.json([julia])),
      http.post('/api/cookbooks/', () => HttpResponse.json({ detail }, { status: 409 })),
    )
    const user = userEvent.setup()
    show('/lookups/cookbooks')

    const form = within(await screen.findByRole('form', { name: 'Add a cookbook' }))
    await user.type(form.getByLabelText('Name'), 'Mastering')
    await choose(user, form.getByLabelText('Author'), julia.name)
    await user.click(form.getByRole('button', { name: 'Add cookbook' }))

    expect(await form.findByText(detail)).toBeInTheDocument()
  })
})
