from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import JSON, Column, DateTime, ForeignKey, Index, Integer, String, Table, Text, text
from sqlalchemy.ext.orderinglist import ordering_list
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.database import Base

if TYPE_CHECKING:
    from app.models.author import Author
    from app.models.cookbook import Cookbook
    from app.models.imports import RecipeImportRecord
    from app.models.ingredient import Ingredient
    from app.models.measurement import Measurement
    from app.models.preparation import Preparation
    from app.models.recipe import RecipeIngredient
    from app.models.user import User

recipe_tags = Table(
    "recipe_tags",
    Base.metadata,
    Column("recipe_id", ForeignKey("recipes.id"), primary_key=True),
    Column("tag_id", ForeignKey("tags.id"), primary_key=True),
)


class Recipe(Base):
    __tablename__ = "recipes"
    # Names are unique per cookbook. SQLite treats NULLs as distinct, so recipes without a cookbook need their own index.
    __table_args__ = (
        Index("uq_recipes_name_cookbook_id", "name", "cookbook_id", unique=True),
        Index("uq_recipes_name_no_cookbook", "name", unique=True, sqlite_where=text("cookbook_id IS NULL")),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(collation="NOCASE"), nullable=False)
    cookbook_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("cookbooks.id"), nullable=True)
    cookbook_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Only for a recipe without a cookbook; a cookbook recipe's author is its cookbook's.
    author_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("authors.id"), nullable=True)
    author: Mapped[Author | None] = relationship(back_populates="recipes")
    active_cook_time: Mapped[int | None] = mapped_column(Integer, nullable=True)  # minutes
    inactive_cook_time: Mapped[int | None] = mapped_column(Integer, nullable=True)  # minutes
    servings: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_url: Mapped[str | None] = mapped_column(String, nullable=True)
    # Generated name of the image files (services/images.py); never a client-supplied filename.
    image: Mapped[str | None] = mapped_column(String, nullable=True)
    # What the recipe and its flags were when someone marked it "Checked" (services/audit.py); it stops counting once they change.
    checked: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    created_user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id"), nullable=False)
    created_user: Mapped[User] = relationship(back_populates="recipes")
    # Steps, requirements, and recipe_ingredients are owned by the recipe and
    # have non-nullable recipe_id columns. Without delete-orphan, SQLAlchemy's
    # default is to NULL that column out when the parent goes away, which fails
    # the NOT NULL constraint — so deleting any recipe with children raised
    # IntegrityError. The cookbook is a shared entity and is not cascaded.
    # ordering_list sets position on append; after reassigning the list, call reorder().
    # id breaks ties between lines added concurrently (equal positions).
    recipe_ingredients: Mapped[list[RecipeIngredient]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="(RecipeIngredient.position, RecipeIngredient.id)",
        collection_class=ordering_list("position"),
    )
    cookbook: Mapped[Cookbook | None] = relationship(back_populates="recipes")
    requirements: Mapped[list[Requirement]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="(Requirement.position, Requirement.id)",
        collection_class=ordering_list("position"),
    )
    steps: Mapped[list[Step]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="(Step.position, Step.id)",
        collection_class=ordering_list("position"),
    )
    tags: Mapped[list[Tag]] = relationship(secondary=recipe_tags, back_populates="recipes")
    # The import this recipe was saved from, if any; deleting the recipe keeps that row.
    source_import: Mapped[RecipeImportRecord | None] = relationship(back_populates="recipe")

    # Read by RecipeSummary, so the list endpoint can leave out the nested rows (step_count is in models/__init__.py).
    @property
    def ingredient_names(self) -> list[str]:
        return [item.ingredient.name for item in self.recipe_ingredients]


class Tag(Base):
    __tablename__ = "tags"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(collation="NOCASE"), unique=True, index=True, nullable=False)
    recipes: Mapped[list[Recipe]] = relationship(secondary=recipe_tags, back_populates="tags")


class Step(Base):
    __tablename__ = "steps"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    text: Mapped[str] = mapped_column(String, nullable=False)
    # Sort key within the recipe; gaps (after a delete) are harmless.
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    recipe_id: Mapped[int] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=False, index=True)
    recipe: Mapped[Recipe] = relationship(back_populates="steps")


class Requirement(Base):
    __tablename__ = "requirements"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    recipe_id: Mapped[int] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String, nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)  # like Step.position
    recipe: Mapped[Recipe] = relationship(back_populates="requirements")


class RecipeIngredient(Base):
    __tablename__ = "recipe_ingredients"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    # An improper fraction, reduced by the service: "3 ½" is 7/2.
    amount_numerator: Mapped[int] = mapped_column(Integer, nullable=False)
    amount_denominator: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default="1")
    position: Mapped[int] = mapped_column(Integer, nullable=False)  # like Step.position
    # The heading the line sits under ("For the sauce"); the recipe shows one wherever it changes from the line above.
    group: Mapped[str | None] = mapped_column(String, nullable=True)
    # What the line's fields can't say: "1-2 cups" (the amount is the larger), "optional", "plus more to serve".
    note: Mapped[str | None] = mapped_column(String, nullable=True)

    recipe_id: Mapped[int] = mapped_column(Integer, ForeignKey("recipes.id"), nullable=False, index=True)
    recipe: Mapped[Recipe] = relationship(back_populates="recipe_ingredients")

    ingredient_id: Mapped[int] = mapped_column(Integer, ForeignKey("ingredients.id"), nullable=False)
    ingredient: Mapped[Ingredient] = relationship(back_populates="recipe_ingredients")

    preparation_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("preparations.id"), nullable=True)
    preparation: Mapped[Preparation | None] = relationship()

    measurement_id: Mapped[int] = mapped_column(Integer, ForeignKey("measurements.id"), nullable=False)
    measurement: Mapped[Measurement] = relationship(back_populates="recipe_ingredients")
