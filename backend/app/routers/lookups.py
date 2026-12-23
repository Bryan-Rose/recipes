"""One CRUD router per name-only lookup. Routes keep their old names and path
parameter names, so URLs, operation ids and the OpenAPI schema are unchanged."""

# FastAPI reads the per-model schema classes from annotations built at runtime.
# pyright: reportInvalidTypeForm=false

from collections.abc import Callable
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.auth import get_current_user
from app.config import Settings, get_settings
from app.database import get_db
from app.models import Author, Cookbook, Ingredient, Measurement, Preparation, Tag, User
from app.schemas.author import AuthorCreate, AuthorUpdate, AuthorWithUse
from app.schemas.duplicates import DuplicateGroup, DuplicateMerge, DuplicateMergeResult, LookupUse
from app.schemas.fields import DbId, IdPath
from app.schemas.ingredient import IngredientCreate, IngredientUpdate, IngredientWithUse
from app.schemas.measurement import MeasurementCreate, MeasurementUpdate, MeasurementWithUse
from app.schemas.preparation import PreparationCreate, PreparationUpdate, PreparationWithUse
from app.schemas.tag import TagCreate, TagUpdate, TagWithUse
from app.services import duplicates, lookup_log, lookup_use
from app.services import lookups as service
from app.services.matching import ALIASES

# Writes a request's changes to the lookup log, as the signed-in user; call it once they're committed.
WriteLog = Callable[[str, list[lookup_log.Change]], None]


def get_write_log(settings: Settings = Depends(get_settings), user: User = Depends(get_current_user)) -> WriteLog:
    username = user.username  # read now: the commit expires user
    return lambda kind, changes: lookup_log.write(settings.lookup_log, username, kind, changes)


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

    def with_use(db: Session, item: M) -> dict:
        return lookup_use.with_use(db, model, [item])[0]

    # Before the /{id} routes, which would read "duplicates" as an id.
    if model in lookup_use.NOT_DUPLICATES:
        _add_duplicates_routes(router, model, noun, ItemId, get_or_404)

    @router.get("/", response_model=list[read], name=f"list_{plural}")
    def list_items(db: Session = Depends(get_db)):
        return lookup_use.with_use(db, model, service.get_items(db, model))

    @router.get(item_path, response_model=read, name=f"get_{noun}")
    def get_item(item_id: ItemId, db: Session = Depends(get_db)):
        return with_use(db, get_or_404(db, item_id))

    @router.post("/", response_model=read, status_code=status.HTTP_201_CREATED, name=f"create_{noun}")
    def create_item(item_in: create, db: Session = Depends(get_db)):
        try:
            return with_use(db, service.create_item(db, model, item_in))
        except service.AliasConflictError:
            raise alias_conflict()

    @router.patch(item_path, response_model=read, name=f"update_{noun}")
    def update_item(item_id: ItemId, item_in: update, db: Session = Depends(get_db), write_log: WriteLog = Depends(get_write_log)):
        item = get_or_404(db, item_id)
        try:
            changes = service.rename_item(db, model, item, item_in.name, keep_old_name=getattr(item_in, "keep_old_name", False))
        except service.AliasConflictError:
            raise alias_conflict()
        except service.ShortAliasError:
            raise invalid("keep_old_name", "An alias needs at least two letters")
        write_log(noun, changes)
        return with_use(db, item)

    @router.post(f"{item_path}/merge/{{into_id}}", response_model=read, name=f"merge_{noun}")
    def merge_item(item_id: ItemId, into_id: IdPath, db: Session = Depends(get_db), write_log: WriteLog = Depends(get_write_log)):
        """Merges this row into into_id: everything that names it names into_id instead, and it's deleted."""
        item, into = get_or_404(db, item_id), get_or_404(db, into_id)
        try:
            changes = service.merge_item(db, model, item, into)
        except service.MergeIntoItselfError:
            raise invalid("into_id", "Can't merge a row into itself", "path")
        write_log(noun, changes)
        return with_use(db, into)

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


def _add_duplicates_routes[M: lookup_use.Deduped](
    router: APIRouter, model: type[M], noun: str, ItemId: object, get_or_404: Callable[[Session, int], M]
) -> None:
    """The Duplicates page's routes, for the kinds it covers."""
    item_path = f"/{{{noun}_id}}"
    pair_path = f"{item_path}/not-duplicates/{{other_id}}"

    @router.get("/duplicates", response_model=list[DuplicateGroup], name=f"list_{noun}_duplicates")
    def list_duplicates(cookbook_id: Annotated[DbId | None, Query()] = None, db: Session = Depends(get_db)):
        """Groups of names that look like the same thing, likeliest first; with a cookbook, only those with a name new from it."""
        if cookbook_id is not None and db.get(Cookbook, cookbook_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
        return [{"rows": rows} for rows in duplicates.suggest(db, model, cookbook_id)]

    @router.post("/duplicates/merge", response_model=DuplicateMergeResult, name=f"merge_{noun}_duplicates")
    def merge_duplicates(group: DuplicateMerge, db: Session = Depends(get_db), write_log: WriteLog = Depends(get_write_log)):
        """Merges a group into one row, all or nothing, and marks not_same_ids as not the same as that row."""
        keep = get_or_404(db, group.keep_id)
        others = [get_or_404(db, row_id) for row_id in group.merge_ids]
        not_same = [get_or_404(db, row_id) for row_id in group.not_same_ids]
        try:
            merged = duplicates.merge_group(db, model, keep, group.keep_name, others, not_same)
        except duplicates.InvalidGroupError as e:
            raise invalid("keep_name", str(e))
        write_log(noun, merged.changes)
        return {"kept": merged.kept, "removed_ids": merged.removed_ids}

    @router.get(f"{item_path}/uses", response_model=list[LookupUse], name=f"list_{noun}_uses")
    def list_uses(item_id: ItemId, db: Session = Depends(get_db)):
        """Up to three recipe lines that name this row."""
        get_or_404(db, item_id)
        return [{"recipe": line.recipe, "line": line} for line in lookup_use.lines_using(db, model, item_id)]

    @router.post(pair_path, status_code=status.HTTP_204_NO_CONTENT, name=f"mark_{noun}_not_duplicate")
    def mark_not_duplicate(item_id: ItemId, other_id: IdPath, db: Session = Depends(get_db), write_log: WriteLog = Depends(get_write_log)):
        """Marks two rows as not the same, so they're never suggested as duplicates. Marking them again changes nothing."""
        item, other = get_or_404(db, item_id), get_or_404(db, other_id)
        if item_id == other_id:
            raise invalid("other_id", "A row is always the same as itself", "path")
        write_log(noun, duplicates.mark_not_same(db, model, item, other))

    @router.delete(pair_path, status_code=status.HTTP_204_NO_CONTENT, name=f"unmark_{noun}_not_duplicate")
    def unmark_not_duplicate(
        item_id: ItemId, other_id: IdPath, db: Session = Depends(get_db), write_log: WriteLog = Depends(get_write_log)
    ):
        """Lets two rows marked as not the same be suggested as duplicates again."""
        item, other = get_or_404(db, item_id), get_or_404(db, other_id)
        if not (changes := duplicates.unmark_not_same(db, model, item, other)):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
        write_log(noun, changes)


def invalid(field: str, msg: str, where: str = "body") -> RequestValidationError:
    """A 422 with the same body shape as a schema validation error, which is what OpenAPI documents."""
    return RequestValidationError([{"type": "value_error", "loc": (where, field), "msg": msg, "input": None}])


def alias_conflict() -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail="That name is already an alias of another row")


routers = [
    _router(Author, "author", AuthorWithUse, AuthorCreate, AuthorUpdate),
    _router(Ingredient, "ingredient", IngredientWithUse, IngredientCreate, IngredientUpdate),
    _router(Measurement, "measurement", MeasurementWithUse, MeasurementCreate, MeasurementUpdate),
    _router(Preparation, "preparation", PreparationWithUse, PreparationCreate, PreparationUpdate),
    _router(Tag, "tag", TagWithUse, TagCreate, TagUpdate),
]
