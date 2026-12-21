"""One CRUD router per name-only lookup. Routes keep their old names and path
parameter names, so URLs, operation ids and the OpenAPI schema are unchanged."""

# FastAPI reads the per-model schema classes from annotations built at runtime.
# pyright: reportInvalidTypeForm=false

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import Author, Ingredient, Measurement, Preparation, Tag
from app.schemas.author import AuthorCreate, AuthorRead, AuthorUpdate
from app.schemas.fields import IdPath
from app.schemas.ingredient import IngredientCreate, IngredientRead, IngredientUpdate
from app.schemas.measurement import MeasurementCreate, MeasurementRead, MeasurementUpdate
from app.schemas.preparation import PreparationCreate, PreparationRead, PreparationUpdate
from app.schemas.tag import TagCreate, TagRead, TagUpdate
from app.services import lookups as service
from app.services.matching import ALIASES


def _router[M: Author | Ingredient | Measurement | Preparation | Tag](
    model: type[M], noun: str, read: type[BaseModel], create: type[BaseModel], update: type[BaseModel]
) -> APIRouter:
    plural = f"{noun}s"
    router = APIRouter(prefix=f"/{plural}", tags=[plural])
    ItemId = Annotated[IdPath, Path(alias=f"{noun}_id")]
    item_path = f"/{{{noun}_id}}"

    def get_or_404(db: Session, item_id: int) -> M:
        item = service.get_item(db, model, item_id)
        if item is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
        return item

    @router.get("/", response_model=list[read], name=f"list_{plural}")
    def list_items(db: Session = Depends(get_db)):
        return service.get_items(db, model)

    @router.get(item_path, response_model=read, name=f"get_{noun}")
    def get_item(item_id: ItemId, db: Session = Depends(get_db)):
        return get_or_404(db, item_id)

    @router.post("/", response_model=read, status_code=status.HTTP_201_CREATED, name=f"create_{noun}")
    def create_item(item_in: create, db: Session = Depends(get_db)):
        try:
            return service.create_item(db, model, item_in)
        except service.AliasConflictError:
            raise alias_conflict()

    @router.patch(item_path, response_model=read, name=f"update_{noun}")
    def update_item(item_id: ItemId, item_in: update, db: Session = Depends(get_db)):
        try:
            return service.update_item(db, get_or_404(db, item_id), item_in)
        except service.AliasConflictError:
            raise alias_conflict()

    @router.post(f"{item_path}/merge/{{into_id}}", response_model=read, name=f"merge_{noun}")
    def merge_item(item_id: ItemId, into_id: IdPath, db: Session = Depends(get_db)):
        """Merges this row into into_id: everything that names it names into_id instead, and it's deleted."""
        item, into = get_or_404(db, item_id), get_or_404(db, into_id)
        try:
            return service.merge_item(db, model, item, into)
        except service.MergeIntoItselfError:
            # Same body shape as a schema validation 422, which is what OpenAPI documents.
            msg = "Can't merge a row into itself"
            raise RequestValidationError([{"type": "value_error", "loc": ("path", "into_id"), "msg": msg, "input": into_id}])

    @router.delete(item_path, status_code=status.HTTP_204_NO_CONTENT, name=f"delete_{noun}")
    def delete_item(item_id: ItemId, db: Session = Depends(get_db)):
        service.delete_item(db, get_or_404(db, item_id))

    if model in ALIASES:

        @router.delete(f"{item_path}/aliases/{{alias_id}}", status_code=status.HTTP_204_NO_CONTENT, name=f"delete_{noun}_alias")
        def delete_alias(item_id: ItemId, alias_id: IdPath, db: Session = Depends(get_db)):
            """Removes one of this row's aliases. Recipes keep the rows they name."""
            if not service.delete_alias(db, model, item_id, alias_id):
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

    return router


def alias_conflict() -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail="That name is already an alias of another row")


routers = [
    _router(Author, "author", AuthorRead, AuthorCreate, AuthorUpdate),
    _router(Ingredient, "ingredient", IngredientRead, IngredientCreate, IngredientUpdate),
    _router(Measurement, "measurement", MeasurementRead, MeasurementCreate, MeasurementUpdate),
    _router(Preparation, "preparation", PreparationRead, PreparationCreate, PreparationUpdate),
    _router(Tag, "tag", TagRead, TagCreate, TagUpdate),
]
