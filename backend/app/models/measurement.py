from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.alias import AliasColumns

if TYPE_CHECKING:
    from app.models.recipe import RecipeIngredient


class Measurement(Base):
    __tablename__ = "measurements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(collation="NOCASE"), unique=True, index=True, nullable=False)
    recipe_ingredients: Mapped[list[RecipeIngredient]] = relationship(back_populates="measurement")
    # selectin: every read schema lists them, so load them for a whole batch of rows at once.
    aliases: Mapped[list[MeasurementAlias]] = relationship(
        back_populates="row", cascade="all, delete-orphan", passive_deletes=True, lazy="selectin", order_by="MeasurementAlias.key"
    )


class MeasurementAlias(AliasColumns):
    __tablename__ = "measurement_aliases"

    row_id: Mapped[int] = mapped_column("measurement_id", ForeignKey("measurements.id", ondelete="CASCADE"), index=True, nullable=False)
    row: Mapped[Measurement] = relationship(back_populates="aliases")
