from sqlalchemy import ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.alias import AliasColumns


class Preparation(Base):
    __tablename__ = "preparations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(collation="NOCASE"), unique=True, index=True, nullable=False)
    # selectin: every read schema lists them, so load them for a whole batch of rows at once.
    aliases: Mapped[list[PreparationAlias]] = relationship(
        back_populates="row", cascade="all, delete-orphan", passive_deletes=True, lazy="selectin", order_by="PreparationAlias.key"
    )


class PreparationAlias(AliasColumns):
    __tablename__ = "preparation_aliases"

    row_id: Mapped[int] = mapped_column("preparation_id", ForeignKey("preparations.id", ondelete="CASCADE"), index=True, nullable=False)
    row: Mapped[Preparation] = relationship(back_populates="aliases")
