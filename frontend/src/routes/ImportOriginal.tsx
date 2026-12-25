import { Link, useParams } from 'react-router'

import { useImport, useRecipe } from '../api/recipes'
import type { ImportDetail } from '../api/types'
import { AuditPanel } from '../components/AuditPanel'
import { OUTCOME, SOURCE } from '../components/cost'
import { ErrorState, Loading } from '../components/Feedback'
import { IngredientSection, MethodSection } from '../components/RecipeBody'

/** What one import sent to Claude, beside the recipe saved from it and where the two differ. */
export function ImportOriginal() {
  const { importId } = useParams()
  const { data: row, isPending, error } = useImport(Number(importId))
  if (isPending) return <Loading what="import" />
  if (error) return <ErrorState error={error} what="import" />

  return (
    <div className="stack">
      <p className="row" style={{ marginTop: 0 }}>
        <Link to="/import-costs">← Import costs</Link>
        {row.recipe && <Link to="/audit">← Check recipes</Link>}
      </p>
      <div className="page-header">
        <h1>Original import</h1>
        {row.recipe && (
          <Link to={`/recipes/${row.recipe.id}/edit`} state={{ importId: row.id }} className="button">
            Edit recipe
          </Link>
        )}
      </div>
      <p className="muted">
        {SOURCE[row.source]}, {new Date(row.created_at).toLocaleString()}:{' '}
        {row.recipe ? (
          <Link to={`/recipes/${row.recipe.id}`}>{row.recipe.name}</Link>
        ) : row.saved ? (
          'recipe deleted'
        ) : (
          OUTCOME[row.outcome].toLowerCase()
        )}
      </p>
      {row.recipe ? (
        <>
          <AuditPanel recipeId={row.recipe.id} />
          <div className="compare-columns">
            <section className="stack" aria-label="Source">
              <Source row={row} />
            </section>
            <section className="stack" aria-label="Recipe">
              <SavedRecipe id={row.recipe.id} />
            </section>
          </div>
        </>
      ) : (
        <Source row={row} />
      )}
    </div>
  )
}

function Source({ row }: { row: ImportDetail }) {
  const file = (part: number) => `/api/imports/${row.id}/original/${part}`
  if (row.original_parts === 0) return <p className="muted">This import is from before originals were kept.</p>
  if (row.source === 'photos')
    return Array.from({ length: row.original_parts }, (_, part) => (
      <img key={part} className="card original-photo" src={file(part)} alt={`Page ${part + 1}`} />
    ))
  return (
    <>
      {row.source === 'cookbook' && (
        <p>
          From {row.book_file}.{' '}
          <a href={file(1)} target="_blank" rel="noreferrer">
            The recipe's HTML
          </a>{' '}
          in the book opens as text.
        </p>
      )}
      {row.source === 'url' && (
        <p>
          Fetched from{' '}
          <a href={row.page_url ?? undefined} target="_blank" rel="noreferrer">
            {row.page_url}
          </a>
          .{' '}
          <a href={file(0)} target="_blank" rel="noreferrer">
            The page's HTML
          </a>
          , as downloaded, opens as text. This was read from it:
        </p>
      )}
      {row.text === null ? (
        <p className="error-box">The text's file is missing from the server.</p>
      ) : (
        <pre className="card original-text">{row.text}</pre>
      )}
    </>
  )
}

function SavedRecipe({ id }: { id: number }) {
  const { data: recipe, isPending, error } = useRecipe(id)
  if (isPending) return <Loading what="recipe" />
  if (error) return <ErrorState error={error} what="this recipe" />
  return (
    <>
      <IngredientSection recipe={recipe} servings={null} />
      <MethodSection steps={recipe.steps} />
      {recipe.notes && (
        <section>
          <h2 className="section-heading">Notes</h2>
          <p className="recipe-notes">{recipe.notes}</p>
        </section>
      )}
    </>
  )
}
