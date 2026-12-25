"""The migrations must build exactly the schema the models describe.

The rest of the suite uses Base.metadata.create_all() for speed, so without
this a model change committed without its migration would pass every test and
then break the real database.
"""

import re
import shutil
from fnmatch import fnmatch
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import String, create_engine, inspect, text

import app.models  # noqa: F401 — registers every model on Base.metadata
from app.database import Base
from scripts.init_db import backup, check_known_revision

BACKEND = Path(__file__).resolve().parent.parent


@pytest.fixture()
def alembic_config(tmp_path: Path) -> Config:
    # No ini file: it would reconfigure logging mid-test-run.
    config = Config()
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    config.attributes["url"] = f"sqlite:///{tmp_path / 'migrated.db'}"
    return config


def test_migrations_match_models(alembic_config: Config):
    command.upgrade(alembic_config, "head")

    engine = create_engine(alembic_config.attributes["url"])
    with engine.connect() as connection:
        diff = compare_metadata(MigrationContext.configure(connection, opts={"render_as_batch": True}), Base.metadata)
    engine.dispose()

    assert diff == [], "models and migrations differ; run `uv run alembic revision --autogenerate -m '...'`"


def test_migrations_keep_the_models_collations(alembic_config: Config):
    """compare_metadata ignores collations, which is how a table rebuild once dropped NOCASE from recipes.name.

    SQLite doesn't reflect them either, so this reads each table's CREATE TABLE text.
    """
    command.upgrade(alembic_config, "head")
    engine = create_engine(alembic_config.attributes["url"])
    with engine.connect() as connection:
        rows = connection.execute(text("SELECT name, sql FROM sqlite_master WHERE type = 'table'")).all()
    ddl: dict[str, str] = {name: sql for name, sql in rows}
    engine.dispose()

    for table in Base.metadata.sorted_tables:
        for column in table.columns:
            if not isinstance(column.type, String):
                continue
            found = re.search(rf'(?:^|[(,])\s*"?{column.name}"?\s+(?:VARCHAR|TEXT)(?:\s+COLLATE\s+"(\w+)")?', ddl[table.name])
            assert found, f"{table.name}.{column.name} missing from the migrated schema"
            assert found.group(1) == column.type.collation, f"{table.name}.{column.name} collation differs"


def test_migrations_downgrade_to_empty_and_back(alembic_config: Config):
    command.upgrade(alembic_config, "head")
    command.downgrade(alembic_config, "base")
    engine = create_engine(alembic_config.attributes["url"])

    assert set(inspect(engine).get_table_names()) == {"alembic_version"}

    command.upgrade(alembic_config, "head")
    assert set(Base.metadata.tables) <= set(inspect(engine).get_table_names())
    engine.dispose()


@pytest.fixture()
def scratch_config(alembic_config: Config, tmp_path: Path) -> Config:
    """alembic_config over a copy of the migrations, so a test can add revisions."""
    shutil.copytree(BACKEND / "migrations", tmp_path / "migrations", ignore=shutil.ignore_patterns("__pycache__"))
    alembic_config.set_main_option("script_location", str(tmp_path / "migrations"))
    return alembic_config


def add_revision(config: Config, upgrade_body: str) -> None:
    script = ScriptDirectory.from_config(config)
    head = script.get_current_head()
    (Path(script.versions) / "next.py").write_text(
        f"from alembic import op\nimport sqlalchemy as sa\n\nrevision = 'next'\ndown_revision = {head!r}\n\n\n"
        f"def upgrade():\n{upgrade_body}\n\n\ndef downgrade():\n    pass\n"
    )


@pytest.mark.parametrize(
    "failure",
    [
        "    op.execute('not sql')",
        # A dangling reference: env.py's foreign key check must roll this back.
        "    op.execute(\"INSERT INTO recipes (name, created_user_id) VALUES ('x', 999)\")",
    ],
)
def test_failed_migration_rolls_back_completely(scratch_config: Config, failure: str):
    command.upgrade(scratch_config, "head")
    before = ScriptDirectory.from_config(scratch_config).get_current_head()
    add_revision(scratch_config, f"    op.create_table('partial', sa.Column('id', sa.Integer, primary_key=True))\n{failure}")

    with pytest.raises(Exception):  # noqa: B017 — any failure will do; the point is what's left behind
        command.upgrade(scratch_config, "head")

    engine = create_engine(scratch_config.attributes["url"])
    with engine.connect() as connection:
        assert "partial" not in inspect(connection).get_table_names()
        assert connection.execute(text("SELECT count(*) FROM recipes")).scalar() == 0
        assert MigrationContext.configure(connection).get_current_revision() == before
    engine.dispose()


def test_backup_before_migrating(scratch_config: Config, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("scripts.init_db.stamp", lambda: "20261125T120000Z")
    engine = create_engine(scratch_config.attributes["url"])
    assert backup(engine, scratch_config) is None  # new database: nothing to lose

    command.upgrade(scratch_config, "head")
    before = ScriptDirectory.from_config(scratch_config).get_current_head()
    assert backup(engine, scratch_config) is None  # already at head

    add_revision(scratch_config, "    pass")
    path = f"{engine.url.database}.pre-{before}-20261125T120000Z.bak"
    assert backup(engine, scratch_config) == path
    copy = create_engine(f"sqlite:///{path}")
    with copy.connect() as connection:
        assert MigrationContext.configure(connection).get_current_revision() == before
    copy.dispose()

    # At the same revision again (e.g. after restoring a copy): a later copy sits beside the first,
    # and one in the same second gets a suffix rather than overwriting it.
    monkeypatch.setattr("scripts.init_db.stamp", lambda: "20261126T120000Z")
    assert backup(engine, scratch_config) == f"{engine.url.database}.pre-{before}-20261126T120000Z.bak"
    Path(path).write_bytes(b"older copy")
    monkeypatch.setattr("scripts.init_db.stamp", lambda: "20261125T120000Z")
    assert backup(engine, scratch_config) == f"{engine.url.database}.pre-{before}-20261125T120000Z-2.bak"
    assert backup(engine, scratch_config) == f"{engine.url.database}.pre-{before}-20261125T120000Z-3.bak"
    assert Path(path).read_bytes() == b"older copy"
    engine.dispose()


@pytest.mark.parametrize("revision", ["a688f6a63a90", "0123456789ab"])  # the head before #194; one from a newer version
def test_database_at_an_unknown_revision_is_refused(alembic_config: Config, revision: str):
    engine = create_engine(alembic_config.attributes["url"])
    check_known_revision(engine, alembic_config)  # new database: nothing to refuse
    command.upgrade(alembic_config, "head")
    check_known_revision(engine, alembic_config)  # at head

    with engine.begin() as connection:
        connection.execute(text("UPDATE alembic_version SET version_num = :revision"), {"revision": revision})
    with pytest.raises(SystemExit) as refused:
        check_known_revision(engine, alembic_config)
    # Older and newer look the same from here, so both ways out are given: --reset alone could delete restorable data.
    message = str(refused.value)
    assert f"revision {revision}, which this version doesn't know" in message
    assert "restore the backup" in message and "Rolling back" in message
    assert "--reset (this deletes its data)" in message
    engine.dispose()


def test_unknown_revision_names_the_backup_to_restore(scratch_config: Config):
    """Roll back after an upgrade: the older version's message points at the copy backup() took before the upgrade."""
    engine = create_engine(scratch_config.attributes["url"])
    command.upgrade(scratch_config, "head")
    add_revision(scratch_config, "    pass")  # a newer version
    path = backup(engine, scratch_config)
    command.upgrade(scratch_config, "head")
    (Path(ScriptDirectory.from_config(scratch_config).versions) / "next.py").unlink()  # back to this version

    with pytest.raises(SystemExit) as refused:
        check_known_revision(engine, scratch_config)
    shown = re.search(r"\((\S+\.bak);", str(refused.value))
    assert shown and path and fnmatch(path, shown[1])
    engine.dispose()


def test_cookbook_import_columns_keep_existing_imports(alembic_config: Config):
    command.upgrade(alembic_config, "e5e581524b93")
    engine = create_engine(alembic_config.attributes["url"])
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO recipe_imports (source, model, input_tokens, output_tokens, cost_usd, outcome, original, original_parts, page_url)"
                " VALUES ('url', 'm', 1, 2, 0.5, 'draft', 'abc', 1, 'https://example.com')"
            )
        )
    command.upgrade(alembic_config, "head")
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT source, cost_usd, original, page_url, book_file, book_sha256, book_piece FROM recipe_imports")
        )
        assert row.one() == ("url", 0.5, "abc", "https://example.com", None, None, None)
    engine.dispose()


def test_audit_columns_keep_existing_rows(alembic_config: Config):
    command.upgrade(alembic_config, "89d41ac71b2f")
    engine = create_engine(alembic_config.attributes["url"])
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO users (id, username, full_name, is_active, is_superuser) VALUES (1, 'cook', 'Cook', 1, 0)"))
        connection.execute(text("INSERT INTO recipes (id, name, created_user_id) VALUES (1, 'Soup', 1)"))
        connection.execute(
            text(
                "INSERT INTO recipe_imports (recipe_id, source, model, input_tokens, output_tokens, outcome, original, original_parts)"
                " VALUES (1, 'text', 'm', 1, 2, 'draft', 'abc', 1)"
            )
        )
    command.upgrade(alembic_config, "head")
    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT r.name, r.checked, i.original, i.draft FROM recipes r JOIN recipe_imports i ON i.recipe_id = r.id")
        )
        assert row.one() == ("Soup", None, "abc", None)

    command.downgrade(alembic_config, "89d41ac71b2f")
    with engine.connect() as connection:
        assert connection.execute(text("SELECT count(*) FROM recipes WHERE name = 'SOUP'")).scalar() == 1  # still NOCASE
    engine.dispose()
