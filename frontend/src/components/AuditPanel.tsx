import { useAudit, useSetChecked } from '../api/audit'
import { describeError } from '../api/errors'
import type { Audit, AuditFlag } from '../api/types'
import { counted } from './counted'
import { ErrorState, Loading } from './Feedback'

const KIND: Record<AuditFlag['kind'], string> = {
  amount: 'Another amount or unit',
  range: 'A range without a note that says so',
  rounded: 'A rounded amount without the original in the notes',
  missing_line: 'Missing ingredient',
  extra_line: 'Ingredient not in the source',
  unchecked_line: 'Couldn’t check this line',
  missing_step: 'Missing from the method',
  changed_step: 'Worded differently',
  extra_step: 'Step not in the source',
  unchecked_method: 'Couldn’t check where the method ends',
}

const ORIGIN: Record<AuditFlag['origin'], string> = {
  draft: 'Already in Claude’s draft',
  later: 'Changed after Claude’s draft',
  unknown: 'Not known whether it was in Claude’s draft',
}

const REASON: Record<NonNullable<Audit['reason']>, string> = {
  typed: 'the recipe was typed by hand',
  no_original: 'the import is from before originals were kept',
  photos: 'the source is photos',
  missing_file: 'the source’s file is missing from the server',
  cut_off: 'the page was so long that only its first part was read',
  no_ingredients: 'no ingredient lines were found in the source',
}

/** How a recipe compares with its source, with a button that takes a flagged one off the Check recipes list. */
export function AuditPanel({ recipeId }: { recipeId: number }) {
  const { data: audit, isPending, error } = useAudit(recipeId)
  const setChecked = useSetChecked(recipeId)
  if (isPending) return <Loading what="check" />
  if (error) return <ErrorState error={error} what="the check" />

  return (
    <section className="card editor-section stack" aria-label="Check">
      <p role="status" style={{ margin: 0 }}>
        {audit.reason
          ? `Can’t be checked automatically: ${REASON[audit.reason]}.`
          : audit.status === 'clean'
            ? 'No differences found. Ingredient names, servings, times and notes aren’t compared.'
            : `${counted(audit.flags.length, 'difference')} from the source${audit.checked ? ', marked as checked' : ''}.`}
      </p>
      {audit.flags.length > 0 && (
        <>
          <ul className="audit-flags" aria-label="Differences">
            {audit.flags.map((flag, index) => (
              // Two flags can be alike, and the list is replaced as a whole.
              <li key={index}>
                <strong>{KIND[flag.kind]}</strong> <span className="muted">{ORIGIN[flag.origin]}</span>
                {flag.source !== null && <div>Source: {flag.source}</div>}
                {flag.recipe !== null && <div>Recipe: {flag.recipe}</div>}
              </li>
            ))}
          </ul>
          <div className="row">
            <button type="button" disabled={setChecked.isPending} onClick={() => setChecked.mutate(audit.checked ? null : audit.fingerprint)}>
              {audit.checked ? 'Take the mark back' : 'Mark as checked'}
            </button>
          </div>
        </>
      )}
      {setChecked.error && <p className="error-box">Couldn’t save the mark: {describeError(setChecked.error)}</p>}
    </section>
  )
}
