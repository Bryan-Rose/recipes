import logging

from fastapi import Depends, FastAPI, Request, status
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.middleware.sessions import SessionMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.auth import get_current_user
from app.config import get_settings
from app.routers import audit, auth, cookbooks, images, imports, lookups, meal_plan, recipes, shopping, users

settings = get_settings()

# uvicorn configures only its own loggers, so app.* INFO lines (import costs) would be dropped.
_app_log = logging.getLogger("app")
_app_log.setLevel(logging.INFO)
_handler = logging.StreamHandler()
_handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
_app_log.addHandler(_handler)

if settings.open_access_warning:
    _app_log.warning(settings.open_access_warning)

# Interactive docs only in debug: they're unauthenticated, and behind the /api
# prefix they break anyway (they fetch /openapi.json from the site root).
app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    docs_url="/docs" if settings.debug else None,
    redoc_url="/redoc" if settings.debug else None,
)
# Holds OIDC state/nonce/PKCE verifier between the redirect to the IdP and the
# callback. Login sessions use their own cookie (see app/auth.py).
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    session_cookie="recipes_oidc",
    max_age=10 * 60,
    same_site="lax",
    https_only=settings.cookie_secure,
)


SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


# Another website can't make a visitor's browser change data here (CSRF). Browsers mark such
# requests with Sec-Fetch-Site; scripts and tests send no header and pass. Middleware, so it
# covers /auth and every router added later.
@app.middleware("http")
async def reject_cross_site_writes(request: Request, call_next):
    if request.method not in SAFE_METHODS and request.headers.get("sec-fetch-site") == "cross-site":
        return JSONResponse(status_code=status.HTTP_403_FORBIDDEN, content={"detail": "Cross-site request refused"})
    return await call_next(request)


# Outermost, so an unknown Host is refused before anything else runs.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.trusted_hosts)


# Duplicate names, deleting a row that is still referenced, and references to
# rows that don't exist all surface as IntegrityError.
@app.exception_handler(IntegrityError)
def integrity_error_handler(_request: Request, exc: IntegrityError):
    # The raw SQLite text names tables and columns, so don't send it.
    if str(exc.orig).startswith("UNIQUE constraint failed"):
        detail = "Already exists"
    else:
        detail = "Still in use, or refers to something that doesn't exist"
    return JSONResponse(status_code=status.HTTP_409_CONFLICT, content={"detail": detail})


signed_in = [Depends(get_current_user)]

app.include_router(auth.router)
app.include_router(cookbooks.router, dependencies=signed_in)
for lookup_router in lookups.routers:
    app.include_router(lookup_router, dependencies=signed_in)
app.include_router(users.router, dependencies=signed_in)
app.include_router(imports.router, dependencies=signed_in)
app.include_router(images.router, dependencies=signed_in)
app.include_router(audit.router, dependencies=signed_in)
app.include_router(shopping.router, dependencies=signed_in)
app.include_router(meal_plan.router, dependencies=signed_in)

app.include_router(recipes.recipe_router, dependencies=signed_in)
app.include_router(recipes.step_router, dependencies=signed_in)
app.include_router(recipes.requirement_router, dependencies=signed_in)
app.include_router(recipes.recipe_ingredient_router, dependencies=signed_in)
