import { useIsMutating } from '@tanstack/react-query'
import { useId, useState } from 'react'
import { Link, NavLink, Navigate, useParams } from 'react-router'

import {
  DUPLICATE_KINDS,
  groupKey,
  useDismissDuplicates,
  useDuplicates,
  useLookupUses,
  useMergeDuplicates,
  type DuplicateKind,
} from '../api/duplicates'
import { describeError } from '../api/errors'
import { useCookbooks } from '../api/lookups'
import type { DuplicateGroup, DuplicateMerge } from '../api/types'
import { Combobox } from '../components/Combobox'
import { counted } from '../components/counted'
import { ErrorState, Loading } from '../components/Feedback'
import { formatIngredient } from '../components/ingredient'

/** Groups shown at a time: a big collection can have thousands, mostly varieties of a plain name. */
const PAGE = 50

export function Duplicates() {
  const { kind = '' } = useParams()
  if (!(kind in DUPLICATE_KINDS)) return <Navigate to="/lookups/duplicates/ingredients" replace />

  return (
    <div className="stack">
      <div className="page-header">
        <h1>Duplicates</h1>
        <Link to={`/lookups/${kind}`}>Back to lookups</Link>
      </div>
      <nav aria-label="Lookup types" className="row lookup-tabs">
        {Object.entries(DUPLICATE_KINDS).map(([tab, label]) => (
          <NavLink key={tab} to={`/lookups/duplicates/${tab}`}>
            {label}
          </NavLink>
        ))}
      </nav>
      <Suggestions key={kind} kind={kind as DuplicateKind} />
    </div>
  )
}

/** What the user has set on a group; the group's own rows give the rest. */
interface Choice {
  /** Row ids left out of the merge. */
  unticked: readonly number[]
  /** The keep box, once edited; null keeps the most used ticked name. */
  typed: string | null
  selected: boolean
}

const UNTOUCHED: Choice = { unticked: [], typed: null, selected: false }

const tickedRows = (group: DuplicateGroup, choice: Choice) => group.rows.filter((row) => !choice.unticked.includes(row.id))

/** The keep box's text. It starts as the most used name (rows come most used first): change that here. */
const keepName = (group: DuplicateGroup, choice: Choice) => choice.typed ?? tickedRows(group, choice)[0]?.name ?? ''

const canMerge = (group: DuplicateGroup, choice: Choice) =>
  tickedRows(group, choice).length > 0 && keepName(group, choice).trim() !== ''

/** A group's name in the keep box is always ticked: a merge keeps it. */
function tickKept(group: DuplicateGroup, choice: Choice): Choice {
  const kept = group.rows.find((row) => row.name === choice.typed?.trim())
  return kept ? { ...choice, unticked: choice.unticked.filter((id) => id !== kept.id) } : choice
}

function mergeOf(group: DuplicateGroup, choice: Choice): DuplicateMerge {
  const ticked = tickedRows(group, choice)
  const name = keepName(group, choice).trim()
  const named = ticked.find((row) => row.name === name)
  const keep = named ?? ticked[0]
  return {
    keep_id: keep.id,
    keep_name: named ? null : name,
    merge_ids: ticked.filter((row) => row !== keep).map((row) => row.id),
    not_same_ids: [...choice.unticked],
  }
}

function Suggestions({ kind }: { kind: DuplicateKind }) {
  const [cookbookId, setCookbookId] = useState<number | null>(null)
  const { data: groups, error, isPending, isFetching, refetch } = useDuplicates(kind, cookbookId)
  const { data: cookbooks } = useCookbooks()
  const [choices, setChoices] = useState<Record<string, Choice>>({})
  const [shown, setShown] = useState(PAGE)
  // A recompute that started before a change would bring settled groups back.
  const saving = useIsMutating() > 0
  const cookbookInput = useId()

  const choiceOf = (group: DuplicateGroup) => choices[groupKey(group)] ?? UNTOUCHED
  const selected = groups?.filter((group) => choiceOf(group).selected && canMerge(group, choiceOf(group))) ?? []

  return (
    <>
      <div className="row">
        <div className="field">
          <label htmlFor={cookbookInput}>New names from</label>
          <Combobox id={cookbookInput} options={cookbooks} value={cookbookId} onChange={setCookbookId} noneLabel="All cookbooks" disabled={saving} />
        </div>
        <button type="button" disabled={isFetching || saving} onClick={() => void refetch()} style={{ alignSelf: 'flex-end' }}>
          {isFetching ? 'Computing…' : 'Recompute'}
        </button>
      </div>
      {isPending ? (
        <Loading what="suggestions" />
      ) : error ? (
        <ErrorState error={error} what="suggestions" />
      ) : (
        <>
          <p role="status">{groups.length === 0 ? 'No duplicates suggested.' : counted(groups.length, 'suggestion')}</p>
          <BulkMerge kind={kind} selected={selected.map((group) => ({ group, choice: choiceOf(group) }))} disabled={isFetching || saving} />
          <ul className="user-list stack" aria-label="Suggested duplicates">
            {groups.slice(0, shown).map((group) => (
              <GroupCard
                key={groupKey(group)}
                kind={kind}
                group={group}
                choice={choiceOf(group)}
                onChange={(choice) => setChoices((current) => ({ ...current, [groupKey(group)]: choice }))}
                disabled={isFetching || saving}
              />
            ))}
          </ul>
          {groups.length > shown && (
            <button type="button" onClick={() => setShown(shown + PAGE)}>
              Show more
            </button>
          )}
        </>
      )}
    </>
  )
}

interface GroupCardProps {
  kind: DuplicateKind
  group: DuplicateGroup
  choice: Choice
  onChange: (choice: Choice) => void
  disabled: boolean
}

function GroupCard({ kind, group, choice, onChange, disabled }: GroupCardProps) {
  const merge = useMergeDuplicates(kind)
  const dismiss = useDismissDuplicates(kind)
  const [showUses, setShowUses] = useState(false)
  const keepId = useId()
  const names = group.rows.map((row) => row.name).join(', ')
  const error = merge.error ?? dismiss.error

  function toggle(id: number) {
    const unticked = choice.unticked.includes(id) ? choice.unticked.filter((other) => other !== id) : [...choice.unticked, id]
    const name = group.rows.find((row) => row.id === id)?.name
    // Unticking the name in the keep box moves the box to the most used one left.
    onChange({ ...choice, unticked, typed: choice.typed?.trim() === name ? null : choice.typed })
  }

  return (
    <li className="card user-card stack" aria-label={names}>
      <form
        className="stack"
        aria-label={`Merge ${names}`}
        onSubmit={(event) => {
          event.preventDefault()
          // Enter in the keep box submits before it blurs.
          const settled = tickKept(group, choice)
          onChange(settled)
          dismiss.reset()
          merge.mutate({ group, merge: mergeOf(group, settled) })
        }}
      >
        <div className="row duplicate-names">
          {group.rows.map((row) => (
            <label key={row.id} className="row name-label">
              <input type="checkbox" checked={!choice.unticked.includes(row.id)} onChange={() => toggle(row.id)} />
              {row.name} ({row.recipe_count})
            </label>
          ))}
        </div>
        <div className="row duplicate-names">
          <div className="field">
            <label htmlFor={keepId}>Keep</label>
            <input
              id={keepId}
              type="text"
              list={`${keepId}-names`}
              autoComplete="off"
              value={keepName(group, choice)}
              onChange={(e) => onChange({ ...choice, typed: e.target.value })}
              // Not on each keystroke: typing "scallions" passes through "scallion", which may be left out on purpose.
              onBlur={() => onChange(tickKept(group, choice))}
            />
            <datalist id={`${keepId}-names`}>
              {group.rows.map((row) => (
                <option key={row.id} value={row.name} />
              ))}
            </datalist>
          </div>
          <button type="submit" className="primary" disabled={disabled || !canMerge(group, choice)}>
            {merge.isPending ? 'Merging…' : 'Merge'}
          </button>
          <button
            type="button"
            disabled={disabled}
            onClick={() => {
              merge.reset()
              dismiss.mutate(group)
            }}
          >
            {dismiss.isPending ? 'Saving…' : 'Not the same'}
          </button>
          <button type="button" className="ghost" aria-expanded={showUses} onClick={() => setShowUses(!showUses)}>
            {showUses ? 'Hide recipes' : 'Show recipes'}
          </button>
          <label className="row name-label">
            <input type="checkbox" checked={choice.selected} onChange={(e) => onChange({ ...choice, selected: e.target.checked })} />
            Select
          </label>
        </div>
      </form>
      {error != null && <p className="error-box">{describeError(error)}</p>}
      {showUses && group.rows.map((row) => <Uses key={row.id} kind={kind} id={row.id} name={row.name} />)}
    </li>
  )
}

function Uses({ kind, id, name }: { kind: DuplicateKind; id: number; name: string }) {
  const { data: uses, isPending, error } = useLookupUses(kind, id)
  if (isPending) return <Loading what="recipes" />
  if (error) return <ErrorState error={error} what="recipes" />
  return (
    <div>
      <strong>{name}</strong>
      {uses.length === 0 && <p className="empty-hint">No recipe uses it.</p>}
      <ul aria-label={`Recipes using ${name}`}>
        {uses.map(({ recipe, line }) => (
          <li key={line.id}>
            {formatIngredient(line, null, null)}
            {line.note && <span className="muted"> ({line.note})</span>} — <Link to={`/recipes/${recipe.id}`}>{recipe.name}</Link>
            {recipe.cookbook && (
              <span className="muted">
                , {recipe.cookbook.name}
                {recipe.cookbook_page != null && `, page ${recipe.cookbook_page}`}
              </span>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

interface Selected {
  group: DuplicateGroup
  choice: Choice
}

// Quoted, since names can hold commas ("onion, yellow").
const quoted = (names: string[]) => names.map((name) => `“${name}”`).join(', ')

/** One line of the summary: which names go into which, and how many recipes use them. */
function summarize({ group, choice }: Selected) {
  const kept = keepName(group, choice).trim()
  const going = tickedRows(group, choice).filter((row) => row.name !== kept)
  const left = group.rows.filter((row) => choice.unticked.includes(row.id)).map((row) => row.name)
  const recipes = going.reduce((sum, row) => sum + row.recipe_count, 0)
  const merged = going.length === 0 ? `“${kept}” stays` : `${quoted(going.map((row) => row.name))} into “${kept}” (${counted(recipes, 'recipe')})`
  return left.length === 0 ? merged : `${merged}; not the same: ${quoted(left)}`
}

/** Merges the selected groups after one summary: a request per group, so one that fails doesn't hold up the rest. */
function BulkMerge({ kind, selected, disabled }: { kind: DuplicateKind; selected: Selected[]; disabled: boolean }) {
  const { mutateAsync } = useMergeDuplicates(kind)
  const [asking, setAsking] = useState(false)
  const [running, setRunning] = useState(false)
  const [report, setReport] = useState<{ merged: number; skipped: string[]; failed: string[] } | null>(null)

  async function run() {
    const removed = new Set<number>()
    const result = { merged: 0, skipped: [] as string[], failed: [] as string[] }
    setRunning(true)
    for (const item of selected) {
      if (item.group.rows.some((row) => removed.has(row.id))) {
        result.skipped.push(summarize(item))
        continue
      }
      try {
        const { removed_ids } = await mutateAsync({ group: item.group, merge: mergeOf(item.group, item.choice) })
        for (const id of removed_ids) removed.add(id)
        result.merged += 1
      } catch (error) {
        result.failed.push(`${summarize(item)}: ${describeError(error)}`)
      }
    }
    setRunning(false)
    setAsking(false)
    setReport(result)
  }

  return (
    <>
      {selected.length > 0 && !asking && (
        <div className="row">
          <button
            type="button"
            disabled={disabled}
            onClick={() => {
              setReport(null)
              setAsking(true)
            }}
          >
            Merge {selected.length} selected
          </button>
        </div>
      )}
      {asking && (
        <section className="card user-card stack" aria-label="Confirm merges">
          <p>Merge these? This cannot be undone.</p>
          <ul aria-label="Merges">
            {selected.map((item) => (
              <li key={groupKey(item.group)}>{summarize(item)}</li>
            ))}
          </ul>
          <div className="row">
            <button type="button" className="primary" disabled={disabled || running || selected.length === 0} onClick={() => void run()}>
              {running ? 'Merging…' : `Merge ${counted(selected.length, 'group')}`}
            </button>
            <button type="button" className="ghost" disabled={running} onClick={() => setAsking(false)}>
              Cancel
            </button>
          </div>
        </section>
      )}
      {report && (
        <div role="status" className="stack">
          <p>
            {counted(report.merged, 'group')} merged, {report.skipped.length} skipped, {report.failed.length} failed.
          </p>
          {report.skipped.length > 0 && (
            <p className="muted">Skipped, since an earlier merge took one of their names: {report.skipped.join('; ')}</p>
          )}
          {report.failed.map((line) => (
            <p key={line} className="error-box">
              {line}
            </p>
          ))}
        </div>
      )}
    </>
  )
}
