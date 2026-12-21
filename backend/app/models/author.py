from typing import TYPE_CHECKING

from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.alias import AliasColumns

if TYPE_CHECKING:
    from app.models.cookbook import Cookbook
    from app.models.recipe import Recipe


class Author(Base):
    __tablename__ = "authors"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(collation="NOCASE"), unique=True, index=True, nullable=False)
    cookbooks: Mapped[list[Cookbook]] = relationship(back_populates="author")
    # Those without a cookbook. passive_deletes="all": leave author_id alone, so deleting an author
    # still named by a recipe fails on the foreign key (a 409) instead of quietly unsetting it.
    recipes: Mapped[list[Recipe]] = relationship(back_populates="author", passive_deletes="all")
    # selectin: every read schema lists them, so load them for a whole batch of rows at once.
    aliases: Mapped[list[AuthorAlias]] = relationship(
        back_populates="row", cascade="all, delete-orphan", passive_deletes=True, lazy="selectin", order_by="AuthorAlias.key"
    )


class AuthorAlias(AliasColumns):
    __tablename__ = "author_aliases"

    row_id: Mapped[int] = mapped_column("author_id", ForeignKey("authors.id", ondelete="CASCADE"), index=True, nullable=False)
    row: Mapped[Author] = relationship(back_populates="aliases")
