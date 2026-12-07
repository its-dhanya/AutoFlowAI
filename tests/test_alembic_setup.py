from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory

from backend.app.db.metadata import target_metadata


PROJECT_ROOT = Path(__file__).resolve().parents[1]
ALEMBIC_CONFIG = PROJECT_ROOT / "backend" / "alembic.ini"
EXPECTED_TABLES = {
    "bays",
    "dealer_inventory",
    "dealers",
    "disruptions",
    "history_orders",
    "interchange",
    "part_fitment",
    "parts",
    "repair_orders",
    "ro_parts",
    "technicians",
    "transfer_matrix",
    "vehicles",
}
PERSISTENCE_TABLES = {"recovery_approvals", "recovery_replans"}


def _config(output_buffer=None):
    return Config(str(ALEMBIC_CONFIG), output_buffer=output_buffer)


def test_alembic_target_metadata_contains_every_source_table():
    assert EXPECTED_TABLES <= set(target_metadata.tables)
    assert PERSISTENCE_TABLES <= set(target_metadata.tables)


def test_initial_revision_is_valid_and_has_no_parent():
    script = ScriptDirectory.from_config(_config())
    revisions = list(script.walk_revisions())

    assert [r.revision for r in revisions] == ["e5c6216f5a90", "c4e8a1f2d7b3", "b7d3c9e6a412"]
    assert revisions[-1].down_revision is None
    assert revisions[0].down_revision == "c4e8a1f2d7b3"
    assert revisions[1].down_revision == "b7d3c9e6a412"


def test_part_delay_revision_adds_part_id():
    import io

    out = io.StringIO()
    command.upgrade(_config(out), "b7d3c9e6a412:head", sql=True)
    sql = out.getvalue()
    assert "ALTER TABLE disruptions ADD COLUMN part_id TEXT" in sql
    assert "REFERENCES parts (part_id)" in sql


def test_upgrade_and_downgrade_render_as_postgresql_sql():
    import io

    upgrade_sql = io.StringIO()
    command.upgrade(_config(upgrade_sql), "head", sql=True)
    upgrade = upgrade_sql.getvalue()
    created_tables = {
        table for table in EXPECTED_TABLES | PERSISTENCE_TABLES if f"CREATE TABLE {table} " in upgrade
    }
    assert created_tables == EXPECTED_TABLES | PERSISTENCE_TABLES
    assert "CREATE INDEX ix_repair_orders_dealer_day" in upgrade
    assert upgrade.index("CREATE TABLE dealers") < upgrade.index("CREATE TABLE bays")
    assert upgrade.index("CREATE TABLE dealers") < upgrade.index("CREATE TABLE parts")
    assert upgrade.index("CREATE TABLE parts") < upgrade.index("CREATE TABLE dealer_inventory")
    assert upgrade.index("CREATE TABLE vehicles") < upgrade.index("CREATE TABLE repair_orders")
    assert upgrade.index("CREATE TABLE repair_orders") < upgrade.index("CREATE TABLE ro_parts")

    downgrade_sql = io.StringIO()
    command.downgrade(_config(downgrade_sql), "head:base", sql=True)
    downgrade = downgrade_sql.getvalue()
    dropped_tables = {
        table for table in EXPECTED_TABLES | PERSISTENCE_TABLES if f"DROP TABLE {table}" in downgrade
    }
    assert dropped_tables == EXPECTED_TABLES | PERSISTENCE_TABLES
    assert downgrade.index("DROP TABLE ro_parts") < downgrade.index("DROP TABLE repair_orders")
    assert downgrade.index("DROP TABLE dealers") > downgrade.index("DROP TABLE bays")
    assert downgrade.index("DROP TABLE recovery_replans") < downgrade.index("DROP TABLE recovery_approvals")


def test_migration_foreign_keys_are_declared_before_dependents():
    script = ScriptDirectory.from_config(_config()).get_revision("b7d3c9e6a412")
    source = script.path and Path(script.path).read_text(encoding="utf-8")

    assert source is not None
    assert 'sa.ForeignKeyConstraint(["dealer_id"], ["dealers.dealer_id"])' in source
    assert 'sa.ForeignKeyConstraint(["part_id"], ["repair_orders.ro_id"])' not in source
    assert 'sa.ForeignKeyConstraint(["ro_id"], ["repair_orders.ro_id"])' in source
    assert 'sa.ForeignKeyConstraint(["target_id"]' not in source
