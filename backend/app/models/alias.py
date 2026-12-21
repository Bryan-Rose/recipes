from sqlalchemy import Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AliasColumns(Base):
    """Another name that finds a lookup row (see services/lookups.py). Each aliased kind has its own table."""

    __abstract__ = True

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String, nullable=False)  # as the user or import wrote it
    # name_key(name): unique within the kind, so two aliases can't match the same name.
    key: Mapped[str] = mapped_column(String, unique=True, nullable=False)
