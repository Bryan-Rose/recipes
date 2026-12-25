import { expect } from '@playwright/test'

import { COOK, expectLoaded, signIn, test } from './helpers'

// `make e2e` imports e2e/book.py's three-recipe EPUB from the command line, twice, before the tests run.
test('recipes imported from a cookbook have its page and photo, and show what they were read from', async ({ page }) => {
  await page.goto('/')
  await signIn(page, COOK)
  await page.getByRole('link', { name: 'Cookbooks', exact: true }).click()
  await page.getByRole('list', { name: 'Cookbooks' }).getByRole('link', { name: 'The E2E Cookbook' }).click()
  await expect(page.getByRole('link', { name: 'Book Soup' })).toHaveCount(1)
  await page.getByRole('link', { name: 'Book Stew' }).click()

  await expect(page.getByRole('heading', { name: 'Book Stew' })).toBeVisible()
  await expect(page.getByText(/p\. 23/)).toBeVisible()
  await expect(page.getByText('Eda Tooey')).toBeVisible()
  // "bookonions" matched the ingredient the first recipe added.
  await expect(page.getByRole('listitem').filter({ hasText: 'bookonion' })).toHaveText('1 ½ bookcups bookonion')
  await expectLoaded(page.getByRole('img', { name: 'Book Stew' }))

  await page.getByRole('link', { name: 'View original' }).click()
  await expect(page.getByText('From book.epub.')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Source' }).getByText('4 minutes: stir.')).toBeVisible()
  const html = page.waitForEvent('popup')
  await page.getByRole('link', { name: "The recipe's HTML" }).click()
  await expect((await html).getByText('<p>Book Stew</p>')).toBeVisible()
})
