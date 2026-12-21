from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.alias import AliasColumns

if TYPE_CHECKING:
    from app.models.recipe import RecipeIngredient


class Ingredient(Base):
    __tablename__ = "ingredients"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(collation="NOCASE"), unique=True, index=True, nullable=False)
    recipe_ingredients: Mapped[list[RecipeIngredient]] = relationship(back_populates="ingredient")
    # selectin: every read schema lists them, so load them for a whole batch of rows at once.
    aliases: Mapped[list[IngredientAlias]] = relationship(
        back_populates="row", cascade="all, delete-orphan", passive_deletes=True, lazy="selectin", order_by="IngredientAlias.key"
    )


class IngredientAlias(AliasColumns):
    __tablename__ = "ingredient_aliases"

    row_id: Mapped[int] = mapped_column("ingredient_id", ForeignKey("ingredients.id", ondelete="CASCADE"), index=True, nullable=False)
    row: Mapped[Ingredient] = relationship(back_populates="aliases")
