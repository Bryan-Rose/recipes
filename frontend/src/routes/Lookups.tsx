import { useId, useState, type ReactNode } from 'react'
import { Link, NavLink, Navigate, useParams } from 'react-router'

import { DUPLICATE_KINDS } from '../api/duplicates'
import { describeError } from '../api/errors'
import {
  authors,
  ingredients,
  measurements,
  preparations,
  tags,
  useAuthors,
  useCookbooks,
  useCreateAuthor,
  useCreateCookbook,
  useDeleteCookbook,
  useRemoveCookbookImage,
  useSetCookbookImage,
  useUpdateCookbook,
} from '../api/lookups'
import { imageUrl } from '../api/recipes'
import type { Cookbook, Lookup, LookupWithUse } from '../api/types'
import { Combobox } from '../components/Combobox'
import { counted } from '../components/counted'
import { canBeAlias, fold, nameKey } from '../components/drafts'
import { ErrorState, Loading } from '../components/Feedback'
import { ImageField } from '../components/ImageField'
import { LookupPicker } from '../components/LookupPicker'

/** The name-only lookups; cookbooks also carry an author, so they get their own list. */
const KINDS = {
  ingredients: { label: 'Ingredients', hooks: ingredients, deleteNote: '' },
  measurements: { label: 'Measurements', hooks: measurements, deleteNote: '' },
  preparations: { label: 'Preparations', hooks: preparations, deleteNote: '' },
  authors: { label: 'Authors', hooks: authors, deleteNote: '' },
  tags: { label: 'Tags', hooks: tags, deleteNote: ' It will be removed from every recipe that has it.' },
}
type Kind = keyof typeof KINDS
type Hooks = (typeof KINDS)[Kind]['hooks']
const TABS = [...Object.entries(KINDS).map(([kind, { label }]) => ({ kind, label })), { kind: 'cookbooks', label: 'Cookbooks' }]

export function Lookups() {
  const { kind = '' } = useParams()
  if (!TABS.some((tab) => tab.kind === kind)) return <Navigate to="/lookups/ingredients" replace />

  return (
    <div className="stack">
      <div className="page-header">
        <h1>Lookups</h1>
        <Link to={`/lookups/duplicates/${kind in DUPLICATE_KINDS ? kind : ''}`}>Find duplicates</Link>
      </div>
      <nav aria-label="Lookup types" className="row lookup-tabs">
        {TABS.map(({ kind: tab, label }) => (
          <NavLink key={tab} to={`/lookups/${tab}`}>
            {label}
          </NavLink>
        ))}
      </nav>
      {/* key: each kind calls different hooks, so it needs its own instance. */}
      {kind === 'cookbooks' ? <CookbookList /> : <LookupList key={kind} kind={kind as Kind} />}
    </div>
  )
}

function LookupList({ kind }: { kind: Kind }) {
  const { label, hooks, deleteNote } = KINDS[kind]
  const { data: items, isPending, error } = hooks.useList()
  const what = label.toLowerCase()
  const [search, setSearch] = useState('')
  const searchId = useId()

  if (isPending) return <Loading what={what} />
  if (error) return <ErrorState error={error} what={what} />
  const rows: LookupWithUse[] = items
  const needle = fold(search)
  const found = rows.filter((item) => [item, ...(item.aliases ?? [])].some(({ name }) => fold(name).includes(needle)))
  return (
    <>
      {rows.length > 0 && (
        <div className="field">
          <label htmlFor={searchId}>Search {what}</label>
          <input id={searchId} type="text" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
      )}
      {rows.length > 0 && found.length === 0 ? (
        <p className="empty-hint">No {what} match “{search.trim()}”.</p>
      ) : (
        <ItemList label={label}>
          {found.map((item) => (
            <LookupRow
              key={item.id}
              item={item}
              others={rows.filter((other) => other.id !== item.id)}
              hooks={hooks}
              deleteNote={deleteNote}
            />
          ))}
        </ItemList>
      )}
    </>
  )
}

interface LookupRowProps {
  item: LookupWithUse
  /** The rows it can be merged into. */
  others: Lookup[]
  hooks: Hooks
  deleteNote: string
}

function LookupRow({ item, others, hooks, deleteNote }: LookupRowProps) {
  const update = hooks.useUpdate()
  const remove = hooks.useDelete()
  const cookbooks = item.cookbook_count === undefined ? '' : ` · ${counted(item.cookbook_count, 'cookbook')}`
  return (
    <Row
      name={item.name}
      detail={counted(item.recipe_count, 'recipe') + cookbooks}
      extra={
        <>
          {item.aliases?.length ? <AliasList item={item} hooks={hooks} /> : null}
          {item.not_duplicates?.length ? <NotDuplicateList item={item} hooks={hooks} /> : null}
        </>
      }
      confirmText={`Delete “${item.name}”?${deleteNote} This cannot be undone.`}
      onDelete={() => remove.mutate(item.id)}
      deleting={remove.isPending}
      deleteError={remove.error}
      editor={(close) => (
        <>
          <NameForm
            initial={item.name}
            saving={update.isPending}
            error={update.error}
            // Tags have no aliases, so nothing could remember the old name.
            offerAlias={item.aliases !== undefined && canBeAlias(item.name)}
            onSave={(name, keepOldName) => update.mutate({ id: item.id, name, keepOldName }, { onSuccess: close })}
            onCancel={close}
          />
          {others.length > 0 && <MergeForm item={item} others={others} hooks={hooks} />}
        </>
      )}
    />
  )
}

/** The other names that find this row; each can be removed, which changes no recipe. */
function AliasList({ item, hooks }: { item: Lookup; hooks: Hooks }) {
  const remove = hooks.useDeleteAlias()
  return (
    <NameList
      intro="Also matches:"
      label={`Aliases of ${item.name}`}
      names={item.aliases ?? []}
      removeLabel={(name) => `Remove alias “${name}”`}
      onRemove={(alias) => {
        if (confirm(`Stop matching “${alias.name}” to “${item.name}”? Recipes keep what they use.`))
          remove.mutate({ id: item.id, aliasId: alias.id })
      }}
      removing={remove.isPending}
      error={remove.error}
    />
  )
}

/** The rows this one was marked "not the same" as; removing one lets the Duplicates page suggest the two again. */
function NotDuplicateList({ item, hooks }: { item: LookupWithUse; hooks: Hooks }) {
  const remove = hooks.useDeleteNotDuplicate()
  return (
    <NameList
      intro="Not the same as:"
      label={`Not the same as ${item.name}`}
      names={item.not_duplicates ?? []}
      removeLabel={(name) => `Allow “${name}” as a duplicate again`}
      onRemove={(other) => remove.mutate({ id: item.id, otherId: other.id })}
      removing={remove.isPending}
      error={remove.error}
    />
  )
}

interface NameListProps {
  intro: string
  label: string
  names: readonly { id: number; name: string }[]
  removeLabel: (name: string) => string
  onRemove: (item: { id: number; name: string }) => void
  removing: boolean
  error: unknown
}

function NameList({ intro, label, names, removeLabel, onRemove, removing, error }: NameListProps) {
  return (
    <div className="stack">
      <div className="row">
        <span className="muted">{intro}</span>
        <ul className="row alias-list" aria-label={label}>
          {names.map((item) => (
            <li key={item.id} className="row">
              {item.name}
              <button type="button" className="ghost" aria-label={removeLabel(item.name)} disabled={removing} onClick={() => onRemove(item)}>
                ×
              </button>
            </li>
          ))}
        </ul>
      </div>
      {error != null && <p className="error-box">{describeError(error)}</p>}
    </div>
  )
}

/** Merges a duplicate into another row: its recipes (and cookbooks, for an author) move over, and it goes. */
function MergeForm({ item, others, hooks }: { item: Lookup; others: Lookup[]; hooks: Hooks }) {
  const merge = hooks.useMerge()
  const [intoId, setIntoId] = useState<number | null>(null)
  const selectId = useId()
  const into = others.find((other) => other.id === intoId)

  return (
    <form
      className="stack"
      aria-label={`Merge ${item.name}`}
      onSubmit={(event) => {
        event.preventDefault()
        if (!into) return
        const prompt = `Merge “${item.name}” into “${into.name}”? Everything using “${item.name}” will use “${into.name}”, and “${item.name}” will be deleted. This cannot be undone.`
        // mutate(): a failure shows through merge.error. On success the row leaves the refreshed list.
        if (confirm(prompt)) merge.mutate({ id: item.id, intoId: into.id })
      }}
    >
      <div className="row">
        <div className="field">
          <label htmlFor={selectId}>Merge into</label>
          <Combobox id={selectId} options={others} value={intoId} onChange={setIntoId} placeholder="Choose…" />
        </div>
        <button type="submit" disabled={!into || merge.isPending} style={{ alignSelf: 'flex-end' }}>
          {merge.isPending ? 'Merging…' : 'Merge'}
        </button>
      </div>
      {merge.error != null && <p className="error-box">{describeError(merge.error)}</p>}
    </form>
  )
}

function CookbookList() {
  const { data: cookbooks, isPending, error } = useCookbooks()

  if (isPending) return <Loading what="cookbooks" />
  if (error) return <ErrorState error={error} what="cookbooks" />
  return (
    <>
      <AddCookbook />
      <ItemList label="Cookbooks">
        {cookbooks.map((cookbook) => (
          <CookbookRow key={cookbook.id} cookbook={cookbook} />
        ))}
      </ItemList>
    </>
  )
}

function AddCookbook() {
  const create = useCreateCookbook()
  const createAuthor = useCreateAuthor()
  const { data: authorList } = useAuthors()
  const [name, setName] = useState('')
  const [authorId, setAuthorId] = useState<number | null>(null)
  const inputId = useId()

  return (
    <form
      className="card stack"
      aria-label="Add a cookbook"
      onSubmit={(event) => {
        event.preventDefault()
        if (authorId === null) return
        create.mutate({ name: name.trim(), author_id: authorId }, { onSuccess: () => setName('') })
      }}
    >
      <h2>Add a cookbook</h2>
      <div className="field-grid">
        <div className="field">
          <label htmlFor={inputId}>Name</label>
          <input id={inputId} required value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <LookupPicker
          label="Author"
          options={authorList}
          value={authorId}
          onChange={setAuthorId}
          onCreate={createAuthor.mutateAsync}
        />
      </div>
      {create.error != null && <p className="error-box">{describeError(create.error)}</p>}
      <div className="row">
        <button type="submit" className="primary" disabled={create.isPending || authorId === null}>
          {create.isPending ? 'Adding…' : 'Add cookbook'}
        </button>
      </div>
    </form>
  )
}

function CookbookRow({ cookbook }: { cookbook: Cookbook }) {
  const remove = useDeleteCookbook()
  const count = cookbook.recipe_count
  const confirmText =
    count === 0
      ? `Delete “${cookbook.name}”? This cannot be undone.`
      : `${count} ${count === 1 ? 'recipe uses' : 'recipes use'} “${cookbook.name}”. ` +
        'They’ll keep their content but lose this cookbook and their page numbers. Delete anyway?'

  return (
    <Row
      name={cookbook.name}
      detail={`${cookbook.author.name} · ${counted(count, 'recipe')}`}
      confirmText={confirmText}
      onDelete={() => remove.mutate(cookbook.id)}
      deleting={remove.isPending}
      deleteError={remove.error}
      editor={(close) => <CookbookForm cookbook={cookbook} close={close} />}
    />
  )
}

function CookbookForm({ cookbook, close }: { cookbook: Cookbook; close: () => void }) {
  const update = useUpdateCookbook()
  const { data: authorList } = useAuthors()
  const [authorId, setAuthorId] = useState(cookbook.author.id)
  const selectId = useId()
  const setImage = useSetCookbookImage(cookbook.id)
  const removeImage = useRemoveCookbookImage(cookbook.id)
  const imageError = setImage.error ?? removeImage.error

  return (
    <>
      <NameForm
        initial={cookbook.name}
        saving={update.isPending}
        error={update.error}
        onSave={(name) => update.mutate({ id: cookbook.id, name, author_id: authorId }, { onSuccess: close })}
        onCancel={close}
      >
        <div className="field">
          <label htmlFor={selectId}>Author</label>
          <Combobox
            id={selectId}
            options={authorList ?? [cookbook.author]}
            value={authorId}
            onChange={(id) => id !== null && setAuthorId(id)}
          />
        </div>
      </NameForm>
      {/* Saves as soon as it's picked, like a recipe's photo; the name and author still need Save. */}
      <ImageField
        src={cookbook.image ? imageUrl(cookbook.image) : null}
        alt="Cookbook cover"
        busy={setImage.isPending || removeImage.isPending}
        error={imageError && describeError(imageError)}
        onPick={(image) => {
          removeImage.reset()
          setImage.mutate(image)
        }}
        onRemove={() => {
          setImage.reset()
          removeImage.mutate()
        }}
      />
    </>
  )
}

function ItemList({ label, children }: { label: string; children: ReactNode[] }) {
  if (children.length === 0) return <p className="empty-hint">No {label.toLowerCase()} yet.</p>
  return (
    <ul className="user-list stack" aria-label={label}>
      {children}
    </ul>
  )
}

interface RowProps {
  name: string
  detail?: string
  /** Shown under the name, whether or not the row is being edited. */
  extra?: ReactNode
  confirmText: string
  onDelete: () => void
  deleting: boolean
  deleteError: unknown
  editor: (close: () => void) => ReactNode
}

function Row({ name, detail, extra, confirmText, onDelete, deleting, deleteError, editor }: RowProps) {
  const [editing, setEditing] = useState(false)

  return (
    <li className="card user-card stack" aria-label={name}>
      <div className="row user-card__head">
        <div>
          <strong>{name}</strong>
          {detail && <span className="muted"> — {detail}</span>}
        </div>
        <div className="row user-card__controls">
          <button type="button" onClick={() => setEditing(!editing)} aria-expanded={editing}>
            Edit
          </button>
          <button
            type="button"
            className="danger"
            disabled={deleting}
            onClick={() => {
              if (confirm(confirmText)) onDelete()
            }}
          >
            Delete
          </button>
        </div>
      </div>
      {extra}
      {editing && editor(() => setEditing(false))}
      {deleteError != null && <p className="error-box">{describeError(deleteError)}</p>}
    </li>
  )
}

interface NameFormProps {
  initial: string
  saving: boolean
  error: unknown
  /** Offers to keep the old name as an alias, when the new one wouldn't already match it. */
  offerAlias?: boolean
  onSave: (name: string, keepOldName: boolean) => void
  onCancel: () => void
  children?: ReactNode
}

function NameForm({ initial, saving, error, offerAlias = false, onSave, onCancel, children }: NameFormProps) {
  const [name, setName] = useState(initial)
  const [keepOldName, setKeepOldName] = useState(false)
  const inputId = useId()
  const canKeepOldName = offerAlias && name.trim() !== '' && nameKey(name) !== nameKey(initial)

  return (
    <form
      className="stack"
      aria-label={`Edit ${initial}`}
      onSubmit={(event) => {
        event.preventDefault()
        onSave(name.trim(), canKeepOldName && keepOldName)
      }}
    >
      <div className="field-grid">
        <div className="field">
          <label htmlFor={inputId}>Name</label>
          <input id={inputId} required value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        {children}
      </div>
      {canKeepOldName && (
        <label className="row name-label">
          <input type="checkbox" checked={keepOldName} onChange={(e) => setKeepOldName(e.target.checked)} />
          Always match “{initial}” to this
        </label>
      )}
      {error != null && <p className="error-box">{describeError(error)}</p>}
      <div className="row">
        <button type="submit" className="primary" disabled={saving}>
          {saving ? 'Saving…' : 'Save'}
        </button>
        <button type="button" className="ghost" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  )
}
