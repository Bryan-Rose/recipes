import { Fragment } from 'react'

import type { Recipe, Step } from '../api/types'
import { formatIngredient } from './ingredient'

/** A recipe's ingredients under their group headings, scaled to `servings` (null: as stored). */
export function IngredientSection({ recipe, servings }: { recipe: Recipe; servings: number | null }) {
  return (
    <section>
      <h2 className="section-heading">Ingredients</h2>
      {recipe.recipe_ingredients.length === 0 ? (
        <p className="empty-hint">None listed.</p>
      ) : (
        runsOf(recipe.recipe_ingredients).map((run) => (
          <Fragment key={run[0].id}>
            {run[0].group && <h3 className="ingredient-group">{run[0].group}</h3>}
            <ul className="ingredient-list" aria-label={run[0].group ?? undefined}>
              {run.map((item) => (
                <li key={item.id}>
                  {formatIngredient(item, recipe.servings ?? null, servings)}
                  {item.note && <span className="ingredient-note"> ({item.note})</span>}
                </li>
              ))}
            </ul>
          </Fragment>
        ))
      )}
    </section>
  )
}

export function MethodSection({ steps }: { steps: Step[] }) {
  return (
    <section>
      <h2 className="section-heading">Method</h2>
      {steps.length === 0 ? (
        <p className="empty-hint">No steps yet.</p>
      ) : (
        <ol className="step-list">
          {steps.map((step) => (
            <li key={step.id}>
              <span>{step.text}</span>
            </li>
          ))}
        </ol>
      )}
    </section>
  )
}

/** Consecutive lines with the same group, in order: a heading shows wherever the group changes. */
function runsOf<T extends { group: string | null }>(lines: T[]): T[][] {
  const runs: T[][] = []
  for (const line of lines) {
    const last = runs.at(-1)
    if (last && last[0].group === line.group) last.push(line)
    else runs.push([line])
  }
  return runs
}
