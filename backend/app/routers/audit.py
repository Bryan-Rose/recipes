from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.models.recipe import Recipe
from app.schemas.audit import AuditOverview, AuditRead, CheckedWrite
from app.schemas.fields import DbId, IdPath
from app.services import audit as audit_service

router = APIRouter(tags=["audit"])


@router.get("/audit/", response_model=AuditOverview)
def list_flagged(
    cookbook_id: Annotated[DbId | None, Query()] = None,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Compares every recipe, or one cookbook's, with what it was imported from. Works with import switched off."""
    return audit_service.overview(db, settings.imports_dir, cookbook_id)


@router.get("/recipes/{recipe_id}/audit", response_model=AuditRead)
def get_audit(recipe_id: IdPath, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    return audit_service.audit(_get_or_404(db, recipe_id), settings.imports_dir)


@router.put("/recipes/{recipe_id}/checked", response_model=AuditRead)
def mark_checked(recipe_id: IdPath, body: CheckedWrite, db: Session = Depends(get_db), settings: Settings = Depends(get_settings)):
    """Takes a flagged recipe off the list, until it changes or gets another flag."""
    try:
        return audit_service.mark(db, _get_or_404(db, recipe_id), settings.imports_dir, body.fingerprint)
    except audit_service.CannotMarkError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="The recipe has no flags, or it changed since this page was loaded"
        ) from exc


@router.delete("/recipes/{recipe_id}/checked", status_code=status.HTTP_204_NO_CONTENT)
def unmark_checked(recipe_id: IdPath, db: Session = Depends(get_db)):
    audit_service.unmark(db, _get_or_404(db, recipe_id))


def _get_or_404(db: Session, recipe_id: int) -> Recipe:
    if (recipe := audit_service.get_recipe(db, recipe_id)) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recipe not found")
    return recipe
