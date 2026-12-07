import { screen, waitFor } from '@testing-library/react'
import type { UserEvent } from '@testing-library/user-event'
import { expect } from 'vitest'

/**
 * Picks `option` in a Combobox by typing `text` into it (nothing: clears it, to show every option) and clicking the option.
 * Waits for its options to load first, since the picked name only shows once they have.
 */
export async function choose(user: UserEvent, combobox: HTMLElement, text: string, option: string | RegExp = text) {
  await waitFor(() => expect(combobox).not.toHaveAttribute('placeholder', 'Loading…'))
  await user.clear(combobox)
  if (text) await user.type(combobox, text)
  await user.click(await screen.findByRole('option', { name: option }))
}
