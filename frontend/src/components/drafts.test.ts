import { describe, expect, it } from 'vitest'

import type { RecipeDraft } from '../api/types'
import { canBeAlias, emptyIngredient, fromImport, groupsOf, isComplete, isFilled, matchName, moveItem, nameKey, toLine } from './drafts'
import matching from '../test/name-matching.json'

describe('isComplete', () => {
  const full = {
    ...emptyIngredient,
    ingredient_id: 1,
    measurement_id: 2,
    preparation_id: 3,
    amount_numerator: 7,
    amount_denominator: 2 as const,
  }

  it('accepts a row with both ids and a fractional amount', () => {
    expect(isComplete(full)).toBe(true)
  })

  it('accepts a row without a preparation', () => {
    expect(isComplete({ ...full, preparation_id: null })).toBe(true)
  })

  it.each(['ingredient_id', 'measurement_id'] as const)('rejects a missing %s', (field) => {
    expect(isComplete({ ...full, [field]: null })).toBe(false)
  })

  it('rejects a zero amount', () => {
    expect(isComplete({ ...full, amount_numerator: 0 })).toBe(false)
  })

  it('starts incomplete', () => {
    expect(isComplete(emptyIngredient)).toBe(false)
  })
})

describe('moveItem', () => {
  it('swaps an item with its neighbour', () => {
    expect(moveItem(['a', 'b', 'c'], 1, -1)).toEqual(['b', 'a', 'c'])
    expect(moveItem(['a', 'b', 'c'], 1, 1)).toEqual(['a', 'c', 'b'])
  })

  it('leaves the ends where they are', () => {
    expect(moveItem(['a', 'b'], 0, -1)).toEqual(['a', 'b'])
    expect(moveItem(['a', 'b'], 1, 1)).toEqual(['a', 'b'])
  })
})

describe('fromImport', () => {
  const draft: RecipeDraft = {
    name: 'Soup',
    servings: 0,
    active_cook_time: 15,
    inactive_cook_time: -5,
    notes: '  ',
    author: 'ana roux',
    author_id: 4,
    ingredients: [
      {
        amount_numerator: 3,
        amount_denominator: 2,
        measurement: 'Cups',
        ingredient: 'shallot',
        preparation: ' ',
        group: 'Base',
        note: 'about',
        ingredient_id: null,
        measurement_id: 2,
        preparation_id: null,
      },
    ],
    requirements: ['Pot'],
    steps: ['Simmer.'],
  }

  it("applies the server's ids and leaves each unmatched name pending", () => {
    const [row] = fromImport(draft).ingredients
    expect(row).toEqual({
      ingredient_id: null,
      measurement_id: 2,
      preparation_id: null,
      amount_numerator: 3,
      amount_denominator: 2,
      group: 'Base',
      note: 'about',
      pending: { ingredient: 'shallot' },
      imported: { ingredient: 'shallot' }, // kept for the "Always match" box once a pick replaces it
    })
    expect(isFilled(row)).toBe(true)
    expect(isComplete(row)).toBe(false)
  })

  it('blanks values the API would reject, and starts with no tags', () => {
    const { scalars } = fromImport(draft)
    expect(scalars).toMatchObject({ name: 'Soup', servings: null, active_cook_time: 15, inactive_cook_time: null, notes: null, tag_ids: [] })
  })

  it("takes the server's author, and leaves an unmatched one pending", () => {
    expect(fromImport(draft)).toMatchObject({ scalars: { author_id: 4 }, pendingAuthor: undefined })
    expect(fromImport({ ...draft, author: ' Pia Lund ', author_id: null })).toMatchObject({
      scalars: { author_id: null },
      pendingAuthor: 'Pia Lund',
    })
    expect(fromImport({ ...draft, author: null, author_id: null })).toMatchObject({ scalars: { author_id: null }, pendingAuthor: undefined })
  })
})

describe('nameKey', () => {
  it.each([
    ['onions', 'onion'],
    ['Onion', 'onion'],
    ['tomatoes', 'tomato'],
    ['berries', 'berry'],
    ['peaches', 'peach'],
    ['glasses', 'glass'],
    ['Yellow Onions ', 'yellow onion'],
    ['glass', 'glass'],
    ['peas', 'pea'],
    ['gas', 'gas'],
    ['All-Purpose Flour', 'all purpose flour'],
    ['jalapeños', 'jalapeno'],
  ])('%s is %s', (name, expected) => {
    expect(nameKey(name)).toBe(expected)
  })
})

describe('canBeAlias', () => {
  it.each([
    ['scallion', true],
    ['oz', true],
    ['T', false],
    ['t ', false],
    ['-t', false],
    ['1 T', false],
  ])('%s is %s', (name, expected) => {
    expect(canBeAlias(name)).toBe(expected)
  })
})

describe('matchName', () => {
  // Shared with the backend's pytest, so the pickers and imports match names the same way.
  it.each(matching.cases)('$name in $stored is $matches', ({ name, stored, matches, ...rest }) => {
    const aliases: Partial<Record<string, string[]>> = ('aliases' in rest && rest.aliases) || {}
    const rows = stored.map((stored, index) => ({ id: index + 1, name: stored, aliases: (aliases[stored] ?? []).map((name, id) => ({ id, name })) }))
    expect(matchName(rows, name)?.name ?? null).toBe(matches)
  })

  it('takes the oldest row when only the key matches, whatever the list order', () => {
    const rows = [{ id: 7, name: 'all purpose flour' }, { id: 3, name: 'all-purpose flour' }]
    expect(matchName(rows, 'all purpose flours')?.id).toBe(3)
  })

  it('takes the oldest row when several differ only by case, whatever the list order', () => {
    const rows = [{ id: 7, name: 'CRÈME' }, { id: 3, name: 'crème' }]
    expect(matchName(rows, 'CRÈME')?.id).toBe(3)
  })

  const rows = [
    { id: 1, name: 'onion' },
    { id: 2, name: 'Tomatoes' },
    { id: 3, name: 'cup' },
  ]

  it('matches by case first, then by singular or plural', () => {
    expect(matchName(rows, 'ONION')?.id).toBe(1)
    expect(matchName(rows, 'onions')?.id).toBe(1)
    expect(matchName(rows, 'tomato')?.id).toBe(2)
    expect(matchName(rows, 'cups')?.id).toBe(3)
    expect(matchName(rows, 'leek')).toBeUndefined()
  })

  it('never takes a kind or variety for its plain name', () => {
    const flours = [{ id: 1, name: 'flour' }, { id: 2, name: 'bread flour' }, ...rows]
    expect(matchName(flours, 'all-purpose flour')).toBeUndefined()
    expect(matchName(flours, 'yellow onion')).toBeUndefined()
  })

  it('prefers an exact name over a plural one', () => {
    expect(matchName([{ id: 1, name: 'greens' }, { id: 2, name: 'green' }], 'green')?.id).toBe(2)
  })
})

describe('toLine', () => {
  it('trims the group and note, and sends blank as none', () => {
    expect(toLine({ ...emptyIngredient, group: ' Sauce ', note: '  ' })).toMatchObject({ group: 'Sauce', note: null })
  })
})

describe('groupsOf', () => {
  it('lists each group once, in order, skipping blanks', () => {
    expect(groupsOf([{ group: 'Dough' }, { group: null }, { group: ' Dough ' }, { group: ' ' }, { group: 'Filling' }])).toEqual([
      'Dough',
      'Filling',
    ])
  })
})

describe('isFilled', () => {
  it('needs an ingredient and a measurement, picked or pending, and an amount', () => {
    expect(isFilled({ ...emptyIngredient, pending: { ingredient: 'leek' } })).toBe(false)
    expect(isFilled({ ...emptyIngredient, measurement_id: 1, pending: { ingredient: 'leek' } })).toBe(true)
    expect(isFilled({ ...emptyIngredient, measurement_id: 1, pending: { ingredient: 'leek' }, amount_numerator: 0 })).toBe(false)
  })
})
