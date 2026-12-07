import { test as base, expect, request, type APIRequestContext, type Locator, type Page } from '@playwright/test'

// Seeded by `make e2e` before the tests run (scripts/create_user.py --password-stdin).
export const COOK = { username: 'cook', password: 'cook-password', fullName: 'Home Cook' }
export const ADMIN = { username: 'admin', password: 'admin-password', fullName: 'Admin' }

/**
 * A made-up client address in 198.18.0.0/16 (benchmarking), which nginx trusts from the private e2e
 * network. Each test's page and apiAs clients sign in from their own, so the suite's many sign-ins
 * stay under the per-address login limit in frontend/nginx.conf; the few other contexts share the
 * runner's address.
 */
const clientAddress = () => `198.18.${Math.floor(Math.random() * 256)}.${Math.floor(Math.random() * 256)}`

export const test = base.extend({
  extraHTTPHeaders: async ({}, use) => use({ 'X-Forwarded-For': clientAddress() }),
})

/** A suffix that keeps names unique across tests sharing one database. */
/** Picks `option` in a Combobox by typing `text` into it (empty: shows every option) and clicking the option. */
export async function choose(combobox: Locator, text: string, option = text) {
  await combobox.click()
  await combobox.fill(text)
  await combobox.page().getByRole('option', { name: option, exact: true }).click()
}

export const unique = () => `${Date.now()}-${Math.floor(Math.random() * 1e6)}`

export async function signIn(page: Page, user: { username: string; password: string }) {
  await page.getByLabel('Username').fill(user.username)
  await page.getByLabel('Password').fill(user.password)
  // exact: the SSO button is "Sign in with …".
  await page.getByRole('button', { name: 'Sign in', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible()
}

/** An API client signed in as `user`, talking to the app the same way the browser does. */
export async function apiAs(baseURL: string, user: { username: string; password: string }): Promise<APIRequestContext> {
  const api = await request.newContext({ baseURL, extraHTTPHeaders: { 'X-Forwarded-For': clientAddress() } })
  const response = await api.post('/api/auth/login', { data: user })
  expect(response.status()).toBe(204)
  return api
}

// A 2×1 PNG: the browser converts it to the JPEGs the API stores.
export const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAYAAAD0In+KAAAADklEQVR4nGP4z8AAQv8BD/kD/YURmXYAAAAASUVORK5CYII=', 'base64')

/** The image has loaded, so the authenticated GET through nginx served a real picture. */
export async function expectLoaded(image: ReturnType<Page['locator']>) {
  await expect(image).toBeVisible()
  await expect.poll(() => image.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth)).toBeGreaterThan(0)
}
