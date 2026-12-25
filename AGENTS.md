## Project state

Two projects in one repo:

- `backend/` — FastAPI app managed by [uv], Python 3.14. Layered as `models/` → `schemas/` → `services/` → `routers/`, with CRUD routes for recipes (their nested steps, requirements and ingredients have create, update and delete routes and are read through `GET /recipes/{id}`) plus authors, cookbooks, ingredients, measurements, preparations, tags, and users. Each name-only lookup also has `POST /{kind}s/{id}/merge/{into_id}` (`services/lookups.py`), which points every reference at the kept row in one transaction and deletes the duplicate. Ingredients, measurements, preparations and authors (not tags) also have aliases, other names that match the row, in one `{kind}_aliases` table each with a unique stored `name_key`: a merge records the merged name as an alias of the kept row and moves its aliases there, the review screen's "Always match" box sends one with `POST /recipes`, and `DELETE /{kind}s/{id}/aliases/{alias_id}` removes one. Renaming with `keep_old_name` (the Lookups page's "Always match" box) saves the old name as an alias too. An alias never shares a key with a row name or another alias of its kind (409), and needs two letters ("t" would also match "T"). Imported names are matched to rows in code, not by Claude: by name, then by alias, ignoring case, surrounding spaces, hyphen versus space, accents and a plural last word, nothing looser (`services/matching.py` on the server, `matchName` in `components/drafts.ts` for the pickers; both run the cases in `frontend/src/test/name-matching.json`). The Duplicates page (`services/duplicates.py`) covers ingredients, measurements and preparations: `GET /{kind}s/duplicates?cookbook_id=` suggests groups of names that look alike (same words in another order, a letter or two apart, one ending in the other; never two whose numbers differ, such as a "14.5-ounce can" and a "15.5-ounce can"), hints that never affect matching; `POST /{kind}s/duplicates/merge` merges a group in one transaction, renaming the kept row if asked; `/{kind}s/{id}/not-duplicates/{other_id}` marks a pair "not the same" (one `{kind}_not_duplicates` table each) so it's never suggested again, or takes that back; and `/{kind}s/{id}/uses` shows a few recipe lines that name a row. Lookup reads carry a `recipe_count` (`services/lookup_use.py`). Every merge, rename and not-the-same change appends a line to the text file `RECIPES_LOOKUP_LOG` (`services/lookup_log.py`), the only record for undoing one by hand. `/shopping-list` is one list shared by every user (`services/shopping.py`): recipes at a servings count (or, for a recipe without one, a number of batches), whose ingredients it sums exactly with `fractions` per ingredient and measurement, and the lines ticked off. Deleting a recipe or lookup row drops it from the list (`ON DELETE CASCADE`). `/meal-plan/meals` is one shared plan of recipes on days, each at optional servings (`services/meal_plan.py`); `POST /meal-plan/shop` adds a date range's meals to the shopping list, summing their servings (or batches) with any already there, and the plan is left as it was. `POST /imports/text`, `/imports/photos` and `/imports/url` have the Claude API parse pasted text, photos of cookbook pages (resized to JPEG in the browser) or a web page into a draft: each ingredient line with its group heading and a note (ranges, "optional"), and the recipe's author (`recipes.author_id`, only for a recipe without a cookbook, whose author is the cookbook's). The prompt holds no stored names, and imports never set tags; the response carries the matched row id for each ingredient, measurement, preparation and author name (null for a new one, which the review screen creates on save). The backend fetches URL pages itself through `services/fetch.py`, which allows public addresses only (SSRF), and sends Claude the page's schema.org Recipe JSON or its visible text for the frontend's review screen (`services/imports.py`). It also fetches the page's picture (the Recipe's `image`, else `og:image`) the same SSRF-safe way and returns its bytes, which the browser converts like an upload; on the review screen that picture, or one of the cookbook-page photos, can become the recipe image; it's on only when `RECIPES_ANTHROPIC_API_KEY` is set. Each parse that returns usage is stored in `recipe_imports` (model, tokens, cost from the hand-kept price table, outcome); `GET /imports/` lists them for the Import costs page, and the review screen sends the draft's `import_id` with `POST /recipes` so the recipe shows its import cost. Each row also keeps what was sent: the pasted text, the photos or the fetched page's whole HTML, as files under `RECIPES_IMPORTS_DIR` named by the row's generated `original`; `GET /imports/{id}` and `GET /imports/{id}/original/{part}` serve them (page HTML as `text/plain`, never rendered) for the original view linked from the recipe and Import costs pages. `scripts/import_book.py` imports a whole EPUB cookbook from the command line, without a review: `services/epub.py` splits it into one piece per recipe (by table of contents, file or title element) and finds each one's page and photo without Claude, then each piece goes through `parse_text`, unmatched names are created, and the recipe is saved with them in one commit. Its `recipe_imports` rows have the source `cookbook`, the book's file name and hash and the piece (`toc-12`), which is how a second run skips what is saved. `services/audit.py` compares a recipe with the source its import read, by fixed rules, without Claude and without storing the result: amounts and units, missing and extra lines, and steps by sentence. What the rules can't settle is flagged as "couldn't check", never passed, and a recipe without source text is "not checkable". Ingredient names aren't compared, and unit aliases are ignored on purpose, since a merged unit would hide there. `recipe_imports.draft` keeps Claude's draft as returned, only to say whether a difference was already in it. `GET /recipes/{id}/audit` feeds the original view, which shows source and recipe side by side; `GET /audit/?cookbook_id=` the Check recipes page (`/audit`), whose frontend query is `manual` (see Caching) since it compares every recipe on each call; `import_book` prints the flags in its summary. `PUT /recipes/{id}/checked` marks a flagged recipe "Checked" (`recipes.checked`: a hash of the content and the flags seen), which stops counting once the content changes or a new flag appears. Passwords are hashed with stdlib scrypt in `services/users.py`. A recipe and a cookbook each have one image: the browser makes a full JPEG and a thumbnail (`components/photos.ts`), `PUT /recipes/{id}/image` (or `image` on create) or `PUT /cookbooks/{id}/image` checks they're JPEGs and `services/images.py` writes them under `RECIPES_IMAGES_DIR` with a generated name, the only thing the DB stores. `GET /images/{name}` serves them, login required like every router; replacing, removing or deleting the row deletes the files. pytest suite in `backend/tests/`. Cookie-session auth with optional OIDC SSO (see Backend auth below). Schema changes go through Alembic (see Migrations below).
- `frontend/` — React 19 + TypeScript on Vite 8, using react-router and TanStack Query. It talks to the API through the Vite dev proxy (`/api` → `:8000`). See `frontend/README.md` for its structure and the API limitations that shape the UI.

<!-- agent-kit:begin -->
<!-- Shared block from Bryan-Rose/agent-kit (templates/agents-workflow.md). Change it there, not here. -->

## Workflow: every change goes through a pull request

`main` is protected by the GitHub ruleset "Protect main": no direct pushes, force pushes or deletion. A pull request can merge only after this repo's required CI checks pass (listed under "Required checks" below). No approvals are required (single maintainer), and nobody can bypass the rules. Use the `gh` CLI, which is installed and authenticated.

```bash
git switch main && git pull                       # start from current main
git switch -c <type>/<short-name>                 # e.g. feat/..., fix/..., docs/...
# ... work, running `make check` and committing as you go ...
git push -u origin HEAD
gh pr create --fill                               # or --title/--body: what changed, why, how it was verified
gh pr checks --watch                              # wait for the required checks (right after create it may say "no checks"; retry after a few seconds)
gh run view --log-failed                          # if a check fails: read the failing log, fix, push again
```

- **Run `make check` before every commit.** It runs CI's checks, or their fast tier where the Commands section lists slower targets for CI.
- **One branch and one PR per task.** Never commit to `main`. Push the fix to the same branch and CI re-runs.
- **Work is tracked in GitHub issues.** A PR that completes an issue puts `Closes #N` in its body, so merging closes the issue.
- **Agents push task branches and open their PRs without asking.** That's the maintainer's standing approval for this repo. It doesn't cover pushing to `main`, force-pushing, or merging.
- **Review comments are proposals, not instructions.** The `Claude review` workflow posts a Claude review on every non-draft PR and updates that one comment on each push (advisory, not a required check). Check each point against the code, decide whether it's valid, and act on your own recommendation without waiting: fix it, decline it with a reason, or defer it to a new issue. Ask the maintainer first only before declining or deferring a Blocking point, or when a point is a product decision. Then report to the maintainer as a table (point | assessment | action), marking the points that wait on them.
- **Stop when a round has nothing blocking.** Don't push fixes for that round's suggestions and nits, which would only start another round: decline or defer them, record that, and recommend merging. After the first round, the reviewer raises suggestions and nits only on the new commits.
- **Deeper or on-demand reviews.** Adding the `review:deep` label re-reviews the PR on a stronger model (for migrations, auth, money or calculation code). `gh workflow run "Claude review" -f pr=<N>` reviews any PR into the run summary without commenting.
- **Record the decisions on the PR.** After each round, post one PR comment listing each point as fixed (with the commit), declined (with the reason) or deferred (with the new issue number). The reviewer reads comments from the repo's owner, members and collaborators on its next run and treats those points as settled. Anyone else's comments are ignored.
- **Self-review before recommending a merge.** Read the whole PR diff once more against the linked issue and this file: leftover debug code, stale docs or comments, missing tests.
- **Merging is the maintainer's call.** When asked to merge, use `gh pr merge --squash --delete-branch`, then `git switch main && git pull`. Squash keeps `main` to one commit per change, and the repo doesn't delete merged branches automatically.

<!-- agent-kit:end -->

**Required checks:** `fast`, `full`

One issue covers a whole feature, backend and frontend together.

## Commands

Backend (run from `backend/`):

```bash
uv sync                                  # install/refresh deps from uv.lock
uv run uvicorn app.main:app --reload     # dev server on :8000
uv run pytest                            # tests
uv run ruff check .                      # lint
uv run python -m scripts.init_db [--reset]  # migrate local app.db to head and seed sample data (starter lookups plus recipes)
uv run python -m scripts.seed_lookups       # add missing starter measurements/preparations/ingredients and measurement aliases; safe to rerun
uv run alembic revision --autogenerate -m "<what changed>"  # after changing a model; review the file
uv run alembic upgrade head                 # apply migrations (init_db also does this)
uv run python -m scripts.create_user <name> --admin [--sso-only]  # create a login (first admin)
uv run python -m scripts.import_book BOOK.epub --user NAME [--run]  # a whole cookbook; without --run it only lists what it would import
uv run python -m scripts.try_import (--text FILE | --photo FILE... | --url URL)  # one import against the real Claude API (costs money); prints draft, cost, time
```

Full stack in containers (run from the repo root):

```bash
docker compose up -d --build                                    # http://localhost:8080
docker compose exec backend python -m scripts.create_user <name> --admin
docker compose exec backend python -m scripts.seed_lookups       # optional starter lookups; never runs on start
```

`compose.yml` runs two images. `frontend/Dockerfile` builds the SPA into nginx, and `frontend/nginx.conf` serves it and proxies `/api/` to `backend:8000` with the prefix stripped, mirroring the Vite dev proxy. `backend/Dockerfile` runs as a non-root user (uid `RECIPES_UID`, default 1000) with SQLite at `/data/app.db` and uploaded images in `/data/images`, bind-mounted from the repo's `./data/` (git-ignored apart from its own `.gitignore`), and runs `init_db --no-seed` (i.e. `alembic upgrade head`) before uvicorn on every start, so deploying a new migration is just a rebuild. Compose passes the repo-root `.env` (see `.env.example`) to the backend, and only `RECIPES_ALLOWED_SUBNETS` to the frontend, whose `docker-entrypoint.d/40-allowed-subnets.sh` renders it into nginx's allow list at start. Only the frontend port is published, on `127.0.0.1` unless `RECIPES_BIND` says otherwise, because production sits behind a reverse proxy (Caddy; see README "Deploying"). The server uses Caddy in Docker with `compose.server.example.yml`, a full compose file. The server keeps the clone in `src/` of its deploy folder and copies that file to `compose.yml` beside `.env` and `data/`, so its build paths are `./src/backend` and `./src/frontend`. **When you change `compose.yml`, make the same change in `compose.server.example.yml`** (keeping its paths), since nothing keeps them in sync. FastAPI's `/docs` and `/redoc` exist only when `RECIPES_DEBUG=true`.

Frontend (run from `frontend/`):

```bash
npm install
npm run dev      # Vite dev server
npm run build    # tsc -b, then vite build — typecheck is part of the build
npm run lint     # oxlint
npm run gen:api  # regenerate src/api/schema.d.ts from the backend — rerun after backend schema changes
```

Note `npm run build` is also the typecheck: `tsconfig.app.json` sets `noEmit`, so `tsc -b` only validates. Run it to check types without a full build.

## Testing

**Every change ships with full test coverage in the same PR, e2e included.** Cover each layer the change touches: backend tests for new endpoints and rules, Vitest for new UI, and an e2e journey in `e2e/tests/` for any user-visible behavior. Run `make e2e` (or `make check-full`) before opening the PR. If a change genuinely has nothing a user can exercise (a refactor, docs, CI), say so in the PR body instead of skipping silently.

**Run `make check` before every commit.** It's the fast tier (~25s): ruff (lint and format), pyright, pytest with a coverage floor, the API contract check, tsc, oxlint and Vitest. CI (`.github/workflows/ci.yml`) runs it on every pull request (and on `main` after merging), then `make fuzz` and `make e2e`. Its `fast` and `full` jobs are required checks: a PR can't merge until both pass. `make check-full` runs all three locally (needs Docker).

| Layer | Where | What goes there |
|---|---|---|
| Backend API/integration | `backend/tests/` | Every endpoint and rule, through the real app via `TestClient`. Use the fixtures in `conftest.py`. |
| Migrations | `backend/tests/test_migrations.py` | Covers drift and upgrade/downgrade on an empty database. A migration that touches existing rows (backfill, new non-null column, type change, split or merge) also needs a test that inserts rows at the previous revision, upgrades, and checks the data. |
| API fuzzing | `backend/tests/fuzz/` | Schemathesis covers every OpenAPI operation automatically. Touch it only to exclude an operation that would break the signed-in session, redirect off-site, or call a paid API (see the comments there). |
| Contract | `frontend/scripts/api-types.sh` | After any backend schema change, run `npm run gen:api` and commit `schema.d.ts`, or `make check` fails. |
| Frontend components | `frontend/src/**/*.test.tsx` | Vitest + Testing Library. The API is mocked with MSW (`src/test/server.ts`), and an unmocked request fails the test. Render with `renderWithProviders` (`src/test/render.tsx`) so the app's real QueryClient and 401 handling apply. Query by role and label, which also enforces accessible markup. |
| End to end | `e2e/tests/` | User journeys in a real browser against the built Docker images, a mock OIDC IdP and a mock Claude API (`e2e/mock-anthropic/`). Users `COOK` and `ADMIN` are seeded by `make e2e` (see `e2e/tests/helpers.ts`). Tests share one database and run serially, so give created data `unique()` names. Import `test` from `./helpers`, not `@playwright/test`: it gives each test its own client address, so the suite stays under nginx's per-address login limit. Reports and failure traces land in `e2e/out/report`. |

- **The coverage floor (`fail_under` in `backend/pyproject.toml`) only goes up.** Raise it when coverage improves; never lower it to make a change pass.
- **Show that a new test can fail.** Break the code it covers, watch it fail, then restore. Several harness bugs in this suite passed silently until checked that way.

## Things that will bite you

- **The backend project root is `backend/`, not the repo root.** `pyproject.toml` lives there, so that's where uv anchors the environment (`backend/.venv`). Running `uv` from the repo root creates a second, wrong venv. Always `cd backend` and go through `uv run` rather than activating a venv by hand.
- **`app/` is importable only because the process runs from `backend/`.** Nothing installs the package; `uvicorn app.main:app` works because `backend/` is on `sys.path`. The Dockerfile reproduces this by `COPY . .` into `WORKDIR /app` and launching from there.
- **Model files use `TYPE_CHECKING`-guarded imports for cross-model relationships** (e.g. `recipe.py` importing `User`/`Cookbook`/`Ingredient`/`Measurement` only under `if TYPE_CHECKING:`). A real, unguarded import between these files creates a circular import and crashes on load — always guard the other side's import the same way when adding a new relationship.
- **`relationship(back_populates=...)` must name the attribute on the *other* class** — not a table name, and not the same relationship's own name (both mistakes have happened here). Getting this wrong doesn't fail at import time; it fails at `configure_mappers()` / first-query time, so it's easy to miss until something actually queries the relationship.
- **SQLite foreign keys are enforced.** `app/database.py` turns on `PRAGMA foreign_keys=ON` for every SQLite connection, including the tests' in-memory engine. Any row you insert, in app code, tests, or `scripts/init_db.py`, must reference rows that already exist, and deleting a row that is still referenced fails.
- **`IntegrityError` becomes 409 app-wide.** A handler in `app/main.py` maps it to a 409 Conflict. Don't catch it per-route. A relationship without `cascade="all, delete-orphan"` makes SQLAlchemy NULL the child's foreign key on delete, which fails on non-nullable columns and also shows up as a 409. Add the cascade for owned children; for shared entities, the 409 is the intended "still in use" behavior.
- **The test `client` is already signed in, as an admin.** `tests/conftest.py` creates `current_user` (username `admin`, `is_superuser=True`, no password) and gives the client a real session cookie. User list tests must allow for that user. For anonymous requests call `client.cookies.clear()`. To test settings-dependent behavior, override `get_settings` via `fastapi_app.dependency_overrides`.
- **Every router except `/auth` requires login.** It is applied in `app/main.py` with `dependencies=signed_in` on `include_router`. A new router must be added the same way, or it will be public. Admin-only routes use `Depends(require_admin)` from `app/auth.py`.
- **Bound integers and timestamps at the API edge.** Use the types in `app/schemas/fields.py`: `DbId`/`IdPath` for ids in bodies and paths, `PositiveInt` for stored counts, `UtcDatetime` for timestamps in read schemas. Plain `int` lets values beyond SQLite's 64-bit range through, which crash as a 500. Plain `datetime` comes back from SQLite without a timezone, and browsers would read it as local time. Fuzzing found both.
- **Update schemas: wrap fields over NOT NULL columns in `Omittable[T]`** (`app/schemas/fields.py`). The field can be left out, but an explicit `null` is a 422. Plain `X | None = None` lets `null` through to the database, where it becomes a 409. `X = Field(default=None)` doesn't work either, because pyright rejects it. Keep `X | None` only where `null` means something, such as clearing `cookbook_id`.
- **The test client shares one session across requests.** The `get_db` override in `conftest.py` rolls back on exceptions. Keep that if you change the override, or every request after a failed one raises `PendingRollbackError`.

## Backend data model

- **This is a shared collection, not per-user recipe boxes.** Every user sees every recipe. `Recipe.created_user_id` is attribution only (who added it) — it is not a visibility or ownership filter, so list/read endpoints should never scope by the requesting user.
- **Owned vs. shared entities, reflected in both models and schemas.** `Step`, `Requirement`, and `RecipeIngredient` only exist nested inside a `Recipe` — no standalone routes, no schema without a parent `Recipe` in context. `Ingredient`, `Measurement`, `Cookbook`, and `User` are independent resources with their own model/schema files and their own CRUD. Schemas reference the latter by id on `Create`/`Update` (e.g. `RecipeIngredientCreate.ingredient_id: DbId`) but nest the full object on `Read` (e.g. `RecipeIngredientRead.ingredient: IngredientRead`) so clients don't need extra round trips to resolve names.
- **Tests build the schema with `create_all()`, real databases with migrations.** `tests/test_migrations.py` fails if the two diverge, so a model change without a migration fails the suite. Never use `create_all()` on a real database: it creates no `alembic_version` row, and `init_db` refuses such a database (recreate it with `--reset`).

## Backend auth

- **Sessions:** login sets an HttpOnly, SameSite=Lax `recipes_session` cookie holding a random token. The `user_sessions` table stores only its SHA-256, so logout and password changes revoke sessions server side. There are no JWTs.
- **Local login:** `POST /auth/login` checks the scrypt hash (`services/users.py`). Unknown usernames are checked against a dummy hash so that timing doesn't leak them. Users created through SSO have `hashed_password = None`.
- **OIDC (optional):** enabled when `RECIPES_OIDC_ISSUER`, `RECIPES_OIDC_CLIENT_ID` and `RECIPES_OIDC_REDIRECT_URI` are set (see `.env.example`). Authlib does the authorization-code flow with PKCE and validates the ID token. Starlette's `SessionMiddleware` (`recipes_oidc` cookie) carries only the state between redirect and callback. Users are matched by `oidc_subject`. Failing that, the first SSO login links to an existing user with the same username and no `oidc_subject`, or creates one if `RECIPES_OIDC_CREATE_USERS` is set.
- **Admins** (`is_superuser`) manage `/users`. Create the first one with `scripts/create_user.py`. Use `--sso-only` to pre-create an admin that an SSO account links to on first login.
- **Login-free mode:** `RECIPES_AUTH_ENABLED=false` makes `get_current_user` return the `household` user (an admin with no password, created on first use by `services/users.py`) for every request, ignoring cookies, and `POST /auth/password` answers 403. Two optional lists limit who can reach it: IPv4 `RECIPES_ALLOWED_SUBNETS`, which nginx enforces, and `RECIPES_ALLOWED_HOSTS`, which the backend enforces with `TrustedHostMiddleware` against DNS rebinding (in either mode when set; `localhost` is always added for the healthcheck). In login-free mode an unset list only logs a warning at start, but `Settings` refuses to load with a malformed subnet or a wildcard host. `/auth/config` reports `auth_enabled`, and the frontend hides Sign out, Account and Users. Tests switch modes with `model_copy(update={"auth_enabled": False})` on the overridden settings (see `tests/test_login_free.py`). The e2e `@no-login` tests run in a second `make e2e` step against a stack recreated in this mode with neither list set.
- **Cross-site guard:** middleware in `app/main.py` answers 403 to any non-GET/HEAD/OPTIONS request with `Sec-Fetch-Site: cross-site`, in both modes. Requests without the header (tests, scripts, Schemathesis) pass.

## Migrations

- **Every change must work on an existing database after `alembic upgrade head`.** Production is upgraded in place on every deploy (see `backend/Dockerfile`), never recreated, so don't assume an empty or freshly seeded database. New non-null columns need a `server_default` or a backfill. Existing rows must stay valid under new constraints. App code must cope with data written by older versions, for example `NULL`s in rows created before a column existed. Test this as described under Testing.
- **Every model change needs a migration.** Run `uv run alembic revision --autogenerate -m "..."` from `backend/`, then read the generated file in `migrations/versions/`. Autogenerate misses some things: column renames come out as drop plus add (which loses data, so rewrite them as `alter_column`), and so do type changes that SQLite reports loosely. It doesn't compare collations at all (`test_migrations_keep_the_models_collations` does). Data backfills must be written by hand.
- **History starts at the 1.0 baseline.** Every earlier migration was squashed into one (#194). `init_db` refuses a database at a revision from before it and says to recreate it with `--reset`.
- **SQLite needs batch mode.** `render_as_batch=True` is set in `migrations/env.py`, so column alters and drops become `with op.batch_alter_table(...)` blocks that rebuild the table (copy, drop, rename). `env.py` turns `PRAGMA foreign_keys` OFF for the migration, which is required for that rebuild, and then runs `PRAGMA foreign_key_check`, failing the migration if it left dangling references.
- **Constraints are named by convention** (`MetaData(naming_convention=...)` in `app/database.py`), so later migrations can drop or alter them by name. Don't remove the convention: existing constraint names depend on it.
- **The database URL comes from app settings** (`RECIPES_DATABASE_URL`), not `alembic.ini`. A post-write hook in `alembic.ini` runs ruff's import sorter on new revisions.

## Backend configuration

`app/config.py` uses pydantic-settings with an `@lru_cache`'d `get_settings()`. Settings load from `backend/.env` (see `.env.example`), except under pytest (`backend/conftest.py` turns that off), and env vars carry a `RECIPES_` prefix, so `app_name` ← `RECIPES_APP_NAME`. Because of the cache, environment changes require a process restart. Routes read settings through `Depends(get_settings)`, so tests swap them with `fastapi_app.dependency_overrides[get_settings]` (see `tests/test_auth.py`).

## Frontend configuration

The React Compiler is enabled via a Babel preset in `vite.config.ts`, so components are auto-memoized — don't add manual `useMemo`/`useCallback`/`memo` for performance without a measured reason. Linting is oxlint (not ESLint), configured in `.oxlintrc.json`.

**Caching: every mutation refetches everything.** `src/queryClient.ts` invalidates all queries when any mutation settles, and the mutation resolves only after the active ones refetch. With a few users and a small dataset that's cheap, so hooks don't invalidate their own keys and data queries keep the default `staleTime` of 0. The exception is a query with `meta: { manual: true }` (the Duplicates and Check recipes pages, whose lists take seconds on a big collection): the refresh skips it, and its mutations edit the cached list instead. Don't add per-hook invalidation; add a hook-level `onSuccess` only for something the global refresh can't do (such as removing a deleted recipe's query, seeding a newly created lookup row, or an optimistic update).

[uv]: https://docs.astral.sh/uv/
