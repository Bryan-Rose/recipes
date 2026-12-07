import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'

import { ApiError } from '../api/client'
import { choose } from '../test/combobox'
import { LookupPicker } from './LookupPicker'

const options = [
  { id: 1, name: 'butter' },
  { id: 2, name: 'flour' },
]

function setup(onCreate = vi.fn()) {
  const onChange = vi.fn()
  const { unmount } = render(<LookupPicker label="Ingredient" options={options} value={null} onChange={onChange} onCreate={onCreate} />)
  return { onChange, onCreate, unmount, user: userEvent.setup(), box: screen.getByLabelText('Ingredient') }
}

describe('LookupPicker', () => {
  it('selects an existing option', async () => {
    const { onChange, user, box } = setup()

    await choose(user, box, 'fl', 'flour')

    expect(onChange).toHaveBeenCalledWith(2)
  })

  it('selects the existing row instead of creating a duplicate, ignoring case and spaces', async () => {
    const { onChange, onCreate, user, box } = setup()

    await user.type(box, '  Butter {Enter}')

    expect(onCreate).not.toHaveBeenCalled()
    expect(onChange).toHaveBeenCalledWith(1)
  })

  it('creates a new row and selects it', async () => {
    const { onChange, onCreate, user, box } = setup(vi.fn().mockResolvedValue({ id: 3, name: 'sugar' }))

    await choose(user, box, 'sugar', 'Add “sugar”')

    expect(onCreate).toHaveBeenCalledWith('sugar')
    await vi.waitFor(() => expect(onChange).toHaveBeenCalledWith(3))
  })

  it.each([
    ['another option is picked', async ({ user, box }: { user: ReturnType<typeof userEvent.setup>; box: HTMLElement }) => await choose(user, box, 'flour')],
    ['the picker is removed', ({ unmount }: { unmount: () => void }) => unmount()],
  ])('ignores a create that resolves after %s', async (_, leave) => {
    let resolve!: (row: { id: number; name: string }) => void
    const { onChange, unmount, user, box } = setup(vi.fn(() => new Promise((r) => (resolve = r))))

    await choose(user, box, 'sugar', 'Add “sugar”')
    expect(screen.getByRole('status')).toHaveTextContent('Adding “sugar”…')
    onChange.mockClear()
    await leave({ user, box, unmount })
    const picks = onChange.mock.calls.length
    resolve({ id: 3, name: 'sugar' })

    await new Promise((r) => setTimeout(r)) // let the awaited create continue
    expect(onChange).toHaveBeenCalledTimes(picks)
    expect(onChange).not.toHaveBeenCalledWith(3)
  })

  it('makes one create at a time', async () => {
    const { onCreate, user, box } = setup(vi.fn(() => new Promise(() => {})))

    await user.type(box, 'sugar{Enter}')
    await user.type(box, 'salt{Enter}')

    expect(onCreate.mock.calls).toEqual([['sugar']])
  })

  it('shows the error when creating fails', async () => {
    const conflict = new ApiError(409, { detail: 'Already exists' }, 'fallback')
    const { onChange, user, box } = setup(vi.fn().mockRejectedValue(conflict))

    await user.type(box, 'sugar{Enter}')

    expect(await screen.findByText('Already exists')).toBeInTheDocument()
    expect(screen.queryByRole('status')).not.toBeInTheDocument()
    expect(onChange).not.toHaveBeenCalled()
  })
})
