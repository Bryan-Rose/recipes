import { expect } from '@playwright/test'

import { COOK, apiAs, choose, signIn, test, unique } from './helpers'

test("a new book's duplicate names are merged or dismissed, and a dismissal can be undone", async ({ page, baseURL }) => {
  const id = unique()
  const api = await apiAs(baseURL!, COOK)
  const add = async (path: string, data: object) => {
    const response = await api.post(`/api/${path}/`, { data })
    expect(response.status()).toBe(201)
    return response.json()
  }
  const book = await add('cookbooks', { name: `E2E Dupes ${id}`, author_id: (await add('authors', { name: `E2E Dupes Author ${id}` })).id })
  const measurement = await add('measurements', { name: `e2e pinch ${id}` })
  // The plain names are in two recipes, so they're the ones to keep.
  const names = ['yellow onion', 'onion, yellow', 'red chili flake', 'flake, red chili'].map((name) => `${id} ${name}`)
  const lines = []
  for (const name of names) {
    const ingredient = await add('ingredients', { name })
    lines.push({ ingredient_id: ingredient.id, measurement_id: measurement.id, amount_numerator: 1, amount_denominator: 1 })
  }
  const inBook = { cookbook_id: book.id, cookbook_page: 42 }
  await add('recipes', { name: `E2E Dupes Soup ${id}`, ...inBook, recipe_ingredients: lines })
  await add('recipes', { name: `E2E Dupes Stew ${id}`, ...inBook, recipe_ingredients: [lines[0], lines[2]] })
  await api.dispose()
  const [onion, onionTwin, chili, chiliTwin] = names

  await page.goto('/lookups')
  await signIn(page, COOK)
  await page.getByRole('link', { name: 'Find duplicates' }).click()
  await choose(page.getByLabel('New names from'), book.name)
  await expect(page.getByText('2 suggestions')).toBeVisible()

  const onions = page.getByRole('listitem', { name: `${onion}, ${onionTwin}`, exact: true })
  await expect(onions.getByRole('checkbox', { name: `${onion} (2)` })).toBeChecked()
  await expect(onions.getByLabel('Keep')).toHaveValue(onion)
  await onions.getByRole('button', { name: 'Show recipes' }).click()
  await expect(onions.getByRole('list', { name: `Recipes using ${onionTwin}` })).toContainText(`E2E Dupes Soup ${id}, ${book.name}, page 42`)
  await onions.getByRole('button', { name: 'Merge', exact: true }).click()
  await expect(page.getByText('1 suggestion', { exact: true })).toBeVisible()

  const chilies = page.getByRole('listitem', { name: `${chili}, ${chiliTwin}`, exact: true })
  await chilies.getByRole('button', { name: 'Not the same' }).click()
  await expect(page.getByText('No duplicates suggested.')).toBeVisible()
  await page.getByRole('button', { name: 'Recompute' }).click()
  await expect(page.getByRole('button', { name: 'Recompute' })).toBeEnabled()
  await expect(page.getByText('No duplicates suggested.')).toBeVisible()

  // The merged name is an alias of the kept row, and the dismissal can be taken back.
  await page.getByRole('link', { name: 'Back to lookups' }).click()
  await page.getByLabel('Search ingredients').fill(id)
  await expect(page.getByRole('list', { name: `Aliases of ${onion}` }).getByRole('listitem')).toHaveText([`${onionTwin}×`])
  await expect(page.getByRole('listitem', { name: onion, exact: true })).toContainText('2 recipes')
  const notSame = page.getByRole('list', { name: `Not the same as ${chili}` })
  await notSame.getByRole('button', { name: `Allow “${chiliTwin}” as a duplicate again` }).click()
  await expect(notSame).toHaveCount(0)

  await page.getByRole('link', { name: 'Find duplicates' }).click()
  await choose(page.getByLabel('New names from'), book.name)
  await expect(chilies).toBeVisible()
})
