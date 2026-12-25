import { useId } from 'react'
import { Link, useSearchParams } from 'react-router'

import { useAuditOverview } from '../api/audit'
import { useCookbooks } from '../api/lookups'
import { Combobox } from '../components/Combobox'
import { counted } from '../components/counted'
import { ErrorState, Loading } from '../components/Feedback'

/** The recipes that differ from what they were imported from and that nobody has marked as checked. */
export function AuditOverview() {
  // In the address, so that coming back from a recipe keeps it.
  const [params, setParams] = useSearchParams()
  const cookbookId = Number(params.get('cookbook')) || null
  const { data, isPending, isFetching, error } = useAuditOverview(cookbookId)
  const { data: cookbooks } = useCookbooks()
  const cookbookInput = useId()

  return (
    <div className="stack">
      <div className="page-header">
        <h1>Check recipes</h1>
      </div>
      <p className="muted">Compares each imported recipe’s amounts, units and steps with the text it was read from.</p>
      <div className="row">
        <div className="field">
          <label htmlFor={cookbookInput}>Cookbook</label>
          <Combobox
            id={cookbookInput}
            options={cookbooks}
            value={cookbookId}
            onChange={(id) => setParams(id === null ? {} : { cookbook: String(id) }, { replace: true })}
            noneLabel="All recipes"
          />
        </div>
      </div>
      {isPending ? (
        <Loading what="check" />
      ) : error ? (
        <ErrorState error={error} what="the check" />
      ) : (
        <>
          <p role="status">
            {data.flagged.length === 0 ? 'Nothing is flagged' : `${counted(data.flagged.length, 'recipe')} flagged`}, {data.clean} clean,{' '}
            {data.checked} marked as checked, {data.not_checkable} couldn’t be checked.{isFetching && ' Checking again…'}
          </p>
          {data.flagged.length > 0 && (
            <ul className="user-list stack" aria-label="Flagged recipes">
              {data.flagged.map((recipe) => (
                <li key={recipe.id} className="card user-card">
                  <Link to={`/imports/${recipe.import_id}`}>{recipe.name}</Link>{' '}
                  <span className="muted">
                    {counted(recipe.flag_count, 'difference')}
                    {recipe.cookbook && `, ${recipe.cookbook}`}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </div>
  )
}
