import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { describe, expect, it, vi } from 'vitest'

import type { Lookup } from '../api/types'
import { Combobox } from './Combobox'

const options = [
  { id: 1, name: 'butter' },
  { id: 2, name: 'all-purpose flour' },
  { id: 3, name: 'bread flour' },
]

interface HarnessProps {
  initial?: number | null
  onCreate?: (name: string) => void
  noneLabel?: string
  list?: readonly Lookup[]
}

function Harness({ initial = null, onCreate, noneLabel, list = options }: HarnessProps) {
  const [value, setValue] = useState<number | null>(initial)
  return (
    <form onSubmit={submitted}>
      <Combobox aria-label="Ingredient" options={list} value={value} onChange={setValue} onCreate={onCreate} noneLabel={noneLabel} />
      <output role="status">{String(value)}</output>
    </form>
  )
}
const submitted = vi.fn((event: { preventDefault: () => void }) => event.preventDefault())

function setup(props: Parameters<typeof Harness>[0] = {}) {
  render(<Harness {...props} />)
  return { user: userEvent.setup(), box: screen.getByRole('combobox', { name: 'Ingredient' }) }
}
const names = () => screen.getAllByRole('option').map((option) => option.textContent)
const picked = () => screen.getByRole('status').textContent

describe('Combobox', () => {
  it('filters by any part of the name, ignoring case, and picks by click', async () => {
    const { user, box } = setup()

    await user.type(box, 'FLOUR')
    expect(names()).toEqual(['all-purpose flour', 'bread flour'])
    await user.click(screen.getByRole('option', { name: 'bread flour' }))

    expect(picked()).toBe('3')
    expect(box).toHaveValue('bread flour')
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument()
  })

  it('works from the keyboard without submitting the form', async () => {
    const { user, box } = setup()

    await user.type(box, 'fl{ArrowDown}{Enter}')
    expect(picked()).toBe('3')
    expect(submitted).not.toHaveBeenCalled()

    // Arrows open the list at the picked option and stop at its ends.
    await user.keyboard('{ArrowDown}{ArrowDown}{ArrowDown}')
    expect(box).toHaveAttribute('aria-activedescendant', screen.getByRole('option', { name: 'bread flour' }).id)
    await user.keyboard('{ArrowUp}{ArrowUp}{ArrowUp}{Enter}')
    expect(picked()).toBe('1')
  })

  it('highlights an exact name match for Enter, even when other names containing it come first', async () => {
    const { user, box } = setup({ list: [{ id: 1, name: 'Kosher salt' }, { id: 2, name: 'Salt' }, { id: 3, name: 'Sea salt' }] })

    await user.type(box, ' SALT {Enter}')

    expect(picked()).toBe('2')
  })

  it('finds a name by its singular or plural instead of offering to add it', async () => {
    const onCreate = vi.fn()
    const { user, box } = setup({ onCreate, list: [{ id: 1, name: 'carrot cake' }, { id: 2, name: 'Carrots' }, { id: 3, name: 'Berry' }] })

    await user.type(box, 'carrot')
    expect(names()).toEqual(['carrot cake', 'Carrots'])
    await user.keyboard('{Enter}')
    expect(picked()).toBe('2')

    await user.clear(box)
    await user.type(box, 'berries') // not part of "Berry", but its plural
    expect(names()).toEqual(['Berry'])
    await user.keyboard('{Enter}')
    expect(picked()).toBe('3')
    expect(onCreate).not.toHaveBeenCalled()
  })

  it('finds a row by an alias and shows which', async () => {
    const onCreate = vi.fn()
    const list = [{ id: 1, name: 'green onion', aliases: [{ id: 9, name: 'scallion' }] }, { id: 2, name: 'leek', aliases: [] }]
    const { user, box } = setup({ onCreate, list })

    await user.type(box, 'Scallions')
    expect(names()).toEqual(['green onion (scallion)'])
    await user.keyboard('{Enter}')
    expect(picked()).toBe('1')
    expect(box).toHaveValue('green onion')

    await user.clear(box)
    await user.type(box, 'green')
    expect(names()).toEqual(['green onion', 'Add “green”']) // part of its name: no alias shown
    expect(onCreate).not.toHaveBeenCalled()
  })

  it('finds a name written with a space for a hyphen, or without its accents', async () => {
    const onCreate = vi.fn()
    const { user, box } = setup({ onCreate, list: [{ id: 1, name: 'all-purpose flour' }, { id: 2, name: 'jalapeño' }] })

    await user.type(box, 'all purpose flour')
    expect(names()).toEqual(['all-purpose flour'])
    await user.keyboard('{Enter}')
    expect(picked()).toBe('1')

    await user.clear(box)
    await user.type(box, 'jalapenos')
    expect(names()).toEqual(['jalapeño'])
    expect(onCreate).not.toHaveBeenCalled()
  })

  it('puts the picked name back on Escape or leaving the field', async () => {
    const { user, box } = setup({ initial: 1 })

    await user.type(box, 'zz')
    expect(screen.getByText('No matches')).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(box).toHaveValue('butter')

    await user.type(box, 'bread')
    await user.tab()
    expect(box).toHaveValue('butter')
    expect(picked()).toBe('1')
  })

  it('clears the choice through the none option', async () => {
    const { user, box } = setup({ initial: 1, noneLabel: 'None' })

    await user.click(box)
    expect(names()).toEqual(['None', 'butter', 'all-purpose flour', 'bread flour'])
    expect(screen.getByRole('option', { name: 'butter' })).toHaveAttribute('aria-selected', 'true') // starts at the picked one
    await user.click(screen.getByRole('option', { name: 'None' }))

    expect(picked()).toBe('null')
    expect(box).toHaveValue('')
  })

  it('offers to add typed text that matches no name exactly', async () => {
    const onCreate = vi.fn()
    const { user, box } = setup({ onCreate })

    await user.type(box, ' Butter ')
    expect(names()).toEqual(['butter']) // an exact match, so nothing to add
    await user.clear(box)
    await user.type(box, ' brown butter {Enter}')

    expect(onCreate).toHaveBeenCalledWith('brown butter')
  })
})
