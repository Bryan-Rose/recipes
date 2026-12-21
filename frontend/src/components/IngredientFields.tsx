import { useId } from 'react'

import {
  useCreateIngredient,
  useCreateMeasurement,
  useCreatePreparation,
  useIngredients,
  useMeasurements,
  usePreparations,
} from '../api/lookups'
import { FRACTIONS, splitAmount } from './amount'
import type { IngredientDraft, LookupKind } from './drafts'
import { LookupPicker } from './LookupPicker'

const ID_FIELD = {
  ingredient: 'ingredient_id',
  measurement: 'measurement_id',
  preparation: 'preparation_id',
} as const satisfies Record<LookupKind, keyof IngredientDraft>

interface IngredientFieldsProps {
  value: IngredientDraft
  // An updater, not a value: a picker's create resolves after later edits to the row, which must survive.
  onChange: (update: (current: IngredientDraft) => IngredientDraft) => void
  disabled?: boolean
  /** The recipe's groups so far, suggested by the Group field. */
  groups?: string[]
}

export function IngredientFields({ value, onChange, disabled, groups = [] }: IngredientFieldsProps) {
  const amountId = useId()
  const groupId = useId()
  const noteId = useId()
  const { whole, fraction } = splitAmount(value.amount_numerator, value.amount_denominator)
  const ingredients = useIngredients()
  const measurements = useMeasurements()
  const preparations = usePreparations()

  const createIngredient = useCreateIngredient()
  const createMeasurement = useCreateMeasurement()
  const createPreparation = useCreatePreparation()

  // Any pick, "None" or "Don't add" settles the field, so its pending name goes, and unticks "Always match".
  function pick(kind: LookupKind, id: number | null) {
    onChange((current) => ({
      ...current,
      [ID_FIELD[kind]]: id,
      pending: current.pending && { ...current.pending, [kind]: undefined },
      remember: current.remember && { ...current.remember, [kind]: undefined },
    }))
  }

  /** The "Always match" box for a field whose imported name a pick replaced. */
  function alias(kind: LookupKind) {
    const name = value.imported?.[kind]
    if (!name || value.pending?.[kind]) return undefined
    return {
      name,
      checked: Boolean(value.remember?.[kind]),
      onChange: (checked: boolean) => onChange((current) => ({ ...current, remember: { ...current.remember, [kind]: checked } })),
    }
  }

  function setAmount(nextWhole: number, nextFraction: number) {
    const [n, d] = nextFraction === -1 ? [0, 1 as const] : FRACTIONS[nextFraction]
    onChange((current) => ({ ...current, amount_numerator: nextWhole * d + n, amount_denominator: d }))
  }

  return (
    <div className="ingredient-fields">
      <div className="field">
        <label htmlFor={amountId}>Amount</label>
        <div className="amount-fields">
          <input
            id={amountId}
            type="number"
            inputMode="numeric"
            min="0"
            step="1"
            placeholder="0"
            // Empty means 0, for "½ cup".
            value={whole || ''}
            disabled={disabled}
            onChange={(event) => setAmount(Math.max(0, Math.floor(Number(event.target.value) || 0)), fraction)}
          />
          <select
            aria-label="Fraction"
            value={fraction}
            disabled={disabled}
            onChange={(event) => setAmount(whole, Number(event.target.value))}
          >
            <option value={-1}>—</option>
            {FRACTIONS.map(([, , glyph], index) => (
              <option key={glyph} value={index}>
                {glyph}
              </option>
            ))}
          </select>
        </div>
      </div>

      <LookupPicker
        label="Measurement"
        options={measurements.data}
        value={value.measurement_id}
        onChange={(id) => pick('measurement', id)}
        pendingName={value.pending?.measurement}
        alias={alias('measurement')}
        onCreate={(name) => createMeasurement.mutateAsync(name)}
        disabled={disabled}
      />

      <LookupPicker
        label="Ingredient"
        options={ingredients.data}
        value={value.ingredient_id}
        onChange={(id) => pick('ingredient', id)}
        pendingName={value.pending?.ingredient}
        alias={alias('ingredient')}
        onCreate={(name) => createIngredient.mutateAsync(name)}
        disabled={disabled}
      />

      <LookupPicker
        label="Preparation"
        options={preparations.data}
        value={value.preparation_id}
        onChange={(id) => pick('preparation', id)}
        pendingName={value.pending?.preparation}
        alias={alias('preparation')}
        onCreate={(name) => createPreparation.mutateAsync(name)}
        disabled={disabled}
        noneLabel="None"
      />

      <div className="field ingredient-fields__wide">
        <label htmlFor={groupId}>Group</label>
        <input
          id={groupId}
          type="text"
          list={`${groupId}-list`}
          placeholder="Sauce"
          value={value.group ?? ''}
          disabled={disabled}
          onChange={(event) => onChange((current) => ({ ...current, group: event.target.value }))}
        />
        <datalist id={`${groupId}-list`}>
          {groups.map((group) => (
            <option key={group} value={group} />
          ))}
        </datalist>
      </div>

      <div className="field ingredient-fields__wide">
        <label htmlFor={noteId}>Note</label>
        <input
          id={noteId}
          type="text"
          placeholder="optional"
          value={value.note ?? ''}
          disabled={disabled}
          onChange={(event) => onChange((current) => ({ ...current, note: event.target.value }))}
        />
      </div>
    </div>
  )
}
