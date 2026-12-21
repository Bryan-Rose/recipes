import { useEffect, useId, useState } from 'react'

import type { Lookup } from '../api/types'
import { matchAlias, matchName, nameKey } from './drafts'

interface ComboboxProps {
  /** For a <label htmlFor>; or give aria-label. */
  id?: string
  'aria-label'?: string
  options: readonly Lookup[] | undefined
  value: number | null
  onChange: (id: number | null) => void
  /** Makes the choice optional: this label becomes a "nothing picked" option at the top. */
  noneLabel?: string
  placeholder?: string
  disabled?: boolean
  /** Offers “Add …” for typed text that matches no option's name. */
  onCreate?: (name: string) => void
}

interface Item {
  label: string
  pick: () => void
}

/**
 * A text field that picks one of `options`: typing narrows the list to names containing the text,
 * arrows move through it, Enter picks, Escape puts the field back. ARIA 1.2 combobox with a listbox.
 */
export function Combobox({
  id,
  'aria-label': ariaLabel,
  options,
  value,
  onChange,
  noneLabel,
  placeholder,
  disabled,
  onCreate,
}: ComboboxProps) {
  const listId = useId()
  const [open, setOpen] = useState(false)
  // What's typed; null shows the picked option's name.
  const [query, setQuery] = useState<string | null>(null)
  // The highlighted item; null highlights the matching name, else the first item.
  const [active, setActive] = useState<number | null>(null)

  const selected = options?.find((option) => option.id === value)
  const needle = query?.trim().toLowerCase() ?? ''
  const items: Item[] = []
  if (noneLabel !== undefined && needle === '') items.push({ label: noneLabel, pick: () => onChange(null) })
  // The same name by case or singular/plural ("carrot" finds "Carrots"), listed even when the text isn't part of it.
  const match = needle === '' ? undefined : matchName(options ?? [], needle)
  // Found through an alias: "green onion (scallion)".
  const alias = match && nameKey(match.name) !== nameKey(needle) ? matchAlias([match], needle)?.alias : undefined
  let exact = -1
  for (const option of options ?? []) {
    if (option === match) exact = items.length
    if (option === match || option.name.toLowerCase().includes(needle)) {
      const label = option === match && alias ? `${option.name} (${alias})` : option.name
      items.push({ label, pick: () => onChange(option.id) })
    }
  }
  if (onCreate && needle !== '' && !match) {
    const name = query!.trim()
    items.push({ label: `Add “${name}”`, pick: () => onCreate(name) })
  }
  const current = Math.min(active ?? Math.max(0, exact), items.length - 1)
  const optionId = (index: number) => `${listId}-${index}`

  useEffect(() => {
    if (open) document.getElementById(optionId(current))?.scrollIntoView?.({ block: 'nearest' })
  })

  function show() {
    if (open) return
    setOpen(true)
    // Start from the picked option, or the top.
    setActive(Math.max(0, items.findIndex((item) => item.label === (selected?.name ?? noneLabel))))
  }

  function close() {
    setOpen(false)
    setQuery(null)
  }

  function pick(item: Item) {
    item.pick()
    close()
  }

  return (
    <div className="combobox">
      <input
        id={id}
        type="text"
        role="combobox"
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        aria-autocomplete="list"
        aria-activedescendant={open && current >= 0 ? optionId(current) : undefined}
        autoComplete="off"
        disabled={disabled}
        placeholder={options === undefined ? 'Loading…' : (placeholder ?? noneLabel)}
        value={query ?? selected?.name ?? ''}
        onClick={show}
        onBlur={close}
        onChange={(event) => {
          setQuery(event.target.value)
          setOpen(true)
          setActive(null)
        }}
        onKeyDown={(event) => {
          if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
            event.preventDefault()
            if (!open) show()
            else setActive(Math.max(0, Math.min(items.length - 1, current + (event.key === 'ArrowDown' ? 1 : -1))))
          } else if (event.key === 'Enter' && open) {
            event.preventDefault() // picking doesn't submit the form
            if (current >= 0) pick(items[current])
          } else if (event.key === 'Escape' && open) {
            event.stopPropagation() // closes the list, not whatever the field sits in
            close()
          }
        }}
      />
      {open && (
        <ul role="listbox" id={listId} className="combobox__list">
          {items.map((item, index) => (
            <li
              key={index}
              id={optionId(index)}
              role="option"
              aria-selected={index === current}
              className="combobox__option"
              onMouseDown={(event) => event.preventDefault()} // keeps focus, so blur doesn't close first
              onClick={() => pick(item)}
            >
              {item.label}
            </li>
          ))}
          {items.length === 0 && <li className="combobox__empty">{options === undefined ? 'Loading…' : 'No matches'}</li>}
        </ul>
      )}
    </div>
  )
}
