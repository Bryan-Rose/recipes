import { expect } from '@playwright/test'

import { choose, COOK, signIn, test } from './helpers'

// The mock Claude reads the pie's 2 bookcups as 1 1/2 (see e2e/book.py).
test('a recipe that differs from its book is listed until someone marks it as checked', async ({ page }) => {
  await page.goto('/')
  await signIn(page, COOK)
  await page.getByRole('link', { name: 'Check recipes' }).click()
  // The recipe list has a Cookbook filter too, and may still be there right after the click.
  await expect(page.getByRole('heading', { name: 'Check recipes' })).toBeVisible()
  await choose(page.getByLabel('Cookbook'), 'E2E', 'The E2E Cookbook')
  const flagged = page.getByRole('list', { name: 'Flagged recipes' })
  await expect(flagged.getByRole('listitem')).toHaveText(['Book Pie 1 difference, The E2E Cookbook'])
  await flagged.getByRole('link', { name: 'Book Pie' }).click()

  await expect(page.getByRole('list', { name: 'Differences' }).getByRole('listitem')).toHaveText(
    /Another amount or unit.*Already in Claude’s draft.*Source: 2 bookcup bookflour.*Recipe: 1 1\/2 bookcup bookflour/,
  )
  await expect(page.getByRole('region', { name: 'Source' }).getByText('2 bookcup bookflour')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Recipe' }).getByText('1 ½ bookcups bookflour')).toBeVisible()

  // Fixing it leads back to a check without differences; putting the mistake back leaves it for the rest and another run.
  for (const [whole, fraction, result] of [
    ['2', '—', /^No differences found/],
    ['1', '½', '1 difference from the source.'],
  ] as const) {
    await page.getByRole('link', { name: 'Edit recipe' }).click()
    await page.getByLabel('Amount').fill(whole)
    await page.getByRole('combobox', { name: 'Fraction' }).selectOption(fraction)
    await page.getByRole('button', { name: 'Save', exact: true }).click()
    await expect(page.getByRole('button', { name: 'Save', exact: true })).toBeHidden()
    await page.getByRole('button', { name: 'Done' }).click()
    await expect(page.getByText(result)).toBeVisible()
  }

  await page.getByRole('button', { name: 'Mark as checked' }).click()
  await expect(page.getByText('1 difference from the source, marked as checked.')).toBeVisible()
  await page.goBack()
  await expect(page.getByText(/^Nothing is flagged, 0 clean, 1 marked as checked, 2 couldn’t be checked\.$/)).toBeVisible()

  // Back on the list once the mark is taken back, which also leaves it as it was for another run of this test.
  await page.goForward()
  await page.getByRole('button', { name: 'Take the mark back' }).click()
  await expect(page.getByRole('button', { name: 'Mark as checked' })).toBeVisible()
  await page.goBack()
  await expect(flagged.getByRole('link', { name: 'Book Pie' })).toBeVisible()
})
