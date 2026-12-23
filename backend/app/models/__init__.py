from sqlalchemy import func, select
from sqlalchemy.orm import column_property

from app.models.author import Author, AuthorAlias  # noqa: F401
from app.models.cookbook import Cookbook
from app.models.imports import RecipeImportRecord  # noqa: F401
from app.models.ingredient import Ingredient, IngredientAlias  # noqa: F401
from app.models.meal_plan import PlannedMeal  # noqa: F401
from app.models.measurement import Measurement, MeasurementAlias  # noqa: F401
from app.models.not_duplicate import IngredientNotDuplicate, MeasurementNotDuplicate, PreparationNotDuplicate  # noqa: F401
from app.models.preparation import Preparation, PreparationAlias  # noqa: F401
from app.models.recipe import Recipe, RecipeIngredient, Requirement, Step, Tag  # noqa: F401
from app.models.session import UserSession  # noqa: F401
from app.models.shopping import ShoppingListCheck, ShoppingListRecipe  # noqa: F401
from app.models.user import User  # noqa: F401

# Counted in SQL as part of each cookbook query; defined here because cookbook.py can't import Recipe.
Cookbook.recipe_count = column_property(  # pyright: ignore[reportAttributeAccessIssue]
    select(func.count(Recipe.id)).where(Recipe.cookbook_id == Cookbook.id).correlate_except(Recipe).scalar_subquery()
)
# For RecipeSummary; counted in SQL so the list doesn't load every step. Defined here to sit with recipe_count.
Recipe.step_count = column_property(  # pyright: ignore[reportAttributeAccessIssue]
    select(func.count(Step.id)).where(Step.recipe_id == Recipe.id).correlate_except(Step).scalar_subquery()
)
