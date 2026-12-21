import { expect, type Page } from '@playwright/test'

import { COOK, apiAs, choose, signIn, test, unique } from './helpers'

/** Imports a one-ingredient recipe (see e2e/mock-anthropic) and waits for the review. */
async function importRecipe(page: Page, name: string, ingredient: string) {
  await page.goto('/recipes/import')
  await page.getByLabel('Recipe text').fill([name, 'cup', ingredient, 'Simmer.'].join('\n'))
  await page.getByRole('button', { name: 'Read recipe' }).click()
  await expect(page.getByRole('heading', { name: 'Review import' })).toBeVisible()
}

// Names start with the id, so "scallions" is the plural of the last word.
test('a ticked "Always match" box makes the next import match through the alias', async ({ page, baseURL }) => {
  const id = unique()
  const kept = `${id} green onion`
  const api = await apiAs(baseURL!, COOK)
  expect((await api.post('/api/ingredients/', { data: { name: kept } })).status()).toBe(201)
  await api.dispose()

  await page.goto('/')
  await signIn(page, COOK)
  await importRecipe(page, `Alias Soup ${id}`, `${id} scallion`)
  await expect(page.getByText(`New: “${id} scallion”, added when you save.`)).toBeVisible()
  await choose(page.getByLabel('Ingredient', { exact: true }), kept)
  await page.getByRole('checkbox', { name: `Always match “${id} scallion” to this` }).check()
  await page.getByRole('button', { name: 'Save recipe' }).click()
  await expect(page.getByRole('heading', { name: `Alias Soup ${id}` })).toBeVisible()

  await importRecipe(page, `Alias Stew ${id}`, `${id} Scallions`)
  await expect(page.getByLabel('Ingredient', { exact: true })).toHaveValue(kept)
  await expect(page.getByText(/New: “.*scallion/i)).toHaveCount(0)

  // The picker says which alias it matched.
  await page.getByLabel('Ingredient', { exact: true }).fill(`${id} scallion`)
  await expect(page.getByRole('option', { name: `${kept} (${id} scallion)` })).toBeVisible()
})

test('a merge records an alias, and removing it makes the name new again', async ({ page, baseURL }) => {
  const id = unique()
  const [kept, merged] = [`${id} green onion`, `${id} scallion`]
  const api = await apiAs(baseURL!, COOK)
  for (const name of [kept, merged]) expect((await api.post('/api/ingredients/', { data: { name } })).status()).toBe(201)
  await api.dispose()

  await page.goto('/lookups/ingredients')
  await signIn(page, COOK)
  const row = page.getByRole('listitem', { name: merged, exact: true })
  await row.getByRole('button', { name: 'Edit' }).click()
  await choose(row.getByLabel('Merge into'), kept)
  page.once('dialog', (dialog) => void dialog.accept())
  await row.getByRole('button', { name: 'Merge' }).click()
  await expect(row).toHaveCount(0)

  const aliases = page.getByRole('list', { name: `Aliases of ${kept}` })
  await expect(aliases.getByRole('listitem')).toHaveText([`${merged}×`])
  page.once('dialog', (dialog) => void dialog.accept())
  await aliases.getByRole('button', { name: `Remove alias “${merged}”` }).click()
  await expect(aliases).toHaveCount(0)

  await importRecipe(page, `Unaliased Soup ${id}`, merged)
  await expect(page.getByText(`New: “${merged}”, added when you save.`)).toBeVisible()
})
