import { useEffect, useId, useRef, useState } from 'react'

import { describeError } from '../api/errors'
import type { Lookup } from '../api/types'
import { Combobox } from './Combobox'
import { canBeAlias, nameKey } from './drafts'

interface LookupPickerProps<T extends Lookup> {
  label: string
  options: readonly T[] | undefined
  value: number | null
  onChange: (id: number | null) => void
  onCreate: (name: string) => Promise<T>
  disabled?: boolean
  /** Makes the field optional: this label becomes a selectable "nothing picked" option. */
  noneLabel?: string
  /** A name to create on save (from an import), shown while nothing is picked. */
  pendingName?: string
  /**
   * The imported name a pick replaced, and whether to remember it as an alias of the picked row. The box shows
   * only for a row the name doesn't already match, and never for a one-letter name.
   */
  alias?: { name: string; checked: boolean; onChange: (checked: boolean) => void }
}

/**
 * A Combobox over one of the lookup tables. Typing a name that isn't there offers “Add …”,
 * which creates the row and picks it; a name that is there (ignoring case) is simply picked,
 * since posting an existing one would be a 409.
 */
export function LookupPicker<T extends Lookup>({
  label,
  options,
  value,
  onChange,
  onCreate,
  disabled,
  noneLabel,
  pendingName,
  alias,
}: LookupPickerProps<T>) {
  const [adding, setAdding] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const inputId = useId()
  const picked = value === null ? undefined : options?.find((option) => option.id === value)
  const offerAlias = alias && picked && canBeAlias(alias.name) && nameKey(alias.name) !== nameKey(picked.name)
  // Bumped by a pick and on unmount: a create resolving after either must not pick, here or in a row that replaced this one.
  const attempt = useRef(0)
  useEffect(
    () => () => {
      attempt.current += 1
    },
    [],
  )

  function pick(id: number | null) {
    attempt.current += 1
    setAdding(null)
    setError(null)
    onChange(id)
  }

  async function create(name: string) {
    if (adding !== null) return // one at a time
    const current = attempt.current
    setAdding(name)
    setError(null)
    try {
      const created = await onCreate(name)
      if (attempt.current === current) pick(created.id)
    } catch (caught) {
      if (attempt.current === current) {
        setAdding(null)
        setError(describeError(caught))
      }
    }
  }

  return (
    <div className="field">
      <label htmlFor={inputId}>{label}</label>
      <Combobox
        id={inputId}
        options={options}
        value={value}
        onChange={pick}
        onCreate={(name) => void create(name)}
        disabled={disabled}
        noneLabel={noneLabel}
        placeholder={noneLabel ?? `Select ${label.toLowerCase()}…`}
      />

      {adding !== null && (
        <p className="muted picker__pending" role="status">
          Adding “{adding}”…
        </p>
      )}
      {error && (
        <p className="error-box" style={{ marginTop: '0.4rem' }}>
          {error}
        </p>
      )}

      {offerAlias && (
        <label className="row picker__pending">
          <input type="checkbox" checked={alias.checked} disabled={disabled} onChange={(event) => alias.onChange(event.target.checked)} />
          Always match “{alias.name}” to this
        </label>
      )}

      {value === null && pendingName && (
        <p className="muted picker__pending">
          New: “{pendingName}”, added when you save.{' '}
          <button type="button" className="ghost" onClick={() => onChange(null)} disabled={disabled}>
            Don’t add
          </button>
        </p>
      )}
    </div>
  )
}
