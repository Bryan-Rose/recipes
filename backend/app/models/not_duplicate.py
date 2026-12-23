from typing import ClassVar

from sqlalchemy import CheckConstraint, ForeignKey, Integer, UniqueConstraint
from sqlalchemy.orm import Mapped, declared_attr, mapped_column

from app.database import Base


class NotDuplicate(Base):
    """Two rows the user marked "not the same", so the Duplicates page never suggests them together.

    One table per kind, like the aliases. The pair is stored lower id first, so it's one row whichever was clicked,
    and it goes when either row is deleted or merged away.
    """

    __abstract__ = True
    rows_table: ClassVar[str]

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    @declared_attr
    def low_id(cls) -> Mapped[int]:
        return mapped_column(ForeignKey(f"{cls.rows_table}.id", ondelete="CASCADE"), nullable=False)

    @declared_attr
    def high_id(cls) -> Mapped[int]:
        return mapped_column(ForeignKey(f"{cls.rows_table}.id", ondelete="CASCADE"), index=True, nullable=False)

    @declared_attr.directive
    def __table_args__(cls) -> tuple:
        return (UniqueConstraint("low_id", "high_id"), CheckConstraint("low_id < high_id", name="ordered"))


class IngredientNotDuplicate(NotDuplicate):
    __tablename__ = "ingredient_not_duplicates"
    rows_table = "ingredients"


class MeasurementNotDuplicate(NotDuplicate):
    __tablename__ = "measurement_not_duplicates"
    rows_table = "measurements"


class PreparationNotDuplicate(NotDuplicate):
    __tablename__ = "preparation_not_duplicates"
    rows_table = "preparations"
