"""Add shim discovery registry and client-uploaded device info.

Safe, additive migration: no existing table/column is touched. Both tables are
optional caches; dropping them loses discovery history and the last uploaded
system report, but never address books, peers, tags or users.
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def _existing_columns(table_name: str) -> set[str] | None:
    inspector = inspect(op.get_bind())
    if not inspector.has_table(table_name):
        return None
    return {column["name"] for column in inspector.get_columns(table_name)}


def _ensure_columns(table_name: str, expected: set[str]) -> bool:
    """Return True when the table is missing; reject an incompatible partial table."""
    existing = _existing_columns(table_name)
    if existing is None:
        return True
    if existing != expected:
        missing = sorted(expected - existing)
        extra = sorted(existing - expected)
        raise RuntimeError(
            f"Cannot resume migration 0004: table {table_name!r} has an unexpected "
            f"schema (missing columns: {missing}; extra columns: {extra}). "
            "Back up the database and reconcile its schema before retrying."
        )
    return False


def _ensure_index(name: str, table_name: str, columns: list[str]) -> None:
    inspector = inspect(op.get_bind())
    indexes = {index["name"]: index for index in inspector.get_indexes(table_name)}
    existing = indexes.get(name)
    if existing is None:
        op.create_index(name, table_name, columns)
    elif existing["column_names"] != columns:
        raise RuntimeError(
            f"Cannot resume migration 0004: index {name!r} has unexpected columns"
        )


def upgrade() -> None:
    # SQLite DDL is not transactional. A prior attempt may have created some
    # or all of these objects before failing to record revision 0004. Resume
    # only when an existing table has the expected columns; preserve its rows.
    if _ensure_columns("discovered_devices", {
        "id", "rustdesk_id", "first_seen", "last_seen", "last_connected",
        "last_disconnected", "last_ip", "source", "seen_count", "online",
    }):
        op.create_table(
            "discovered_devices",
            sa.Column("id", sa.String(36), primary_key=True),
            sa.Column("rustdesk_id", sa.String(64), nullable=False),
            sa.Column("first_seen", sa.DateTime(), nullable=False),
            sa.Column("last_seen", sa.DateTime(), nullable=False),
            sa.Column("last_connected", sa.DateTime(), nullable=True),
            sa.Column("last_disconnected", sa.DateTime(), nullable=True),
            sa.Column("last_ip", sa.String(64), nullable=False, server_default=""),
            sa.Column("source", sa.String(16), nullable=False, server_default=""),
            sa.Column("seen_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("online", sa.Boolean(), nullable=False, server_default="0"),
            sa.UniqueConstraint("rustdesk_id", name="uq_discovered_rustdesk"),
        )
    inspector = inspect(op.get_bind())
    pk_columns = inspector.get_pk_constraint("discovered_devices").get("constrained_columns") or []
    if pk_columns != ["id"]:
        raise RuntimeError("Cannot resume migration 0004: discovered_devices has an unexpected primary key")
    unique_sets = {tuple(c["column_names"]) for c in inspector.get_unique_constraints("discovered_devices")}
    if ("rustdesk_id",) not in unique_sets:
        raise RuntimeError("Cannot resume migration 0004: discovered_devices lacks unique rustdesk_id constraint")
    _ensure_index("ix_discovered_devices_last_seen", "discovered_devices", ["last_seen"])
    _ensure_index("ix_discovered_devices_online", "discovered_devices", ["online"])

    if _ensure_columns("device_info", {
        "rustdesk_id", "hostname", "username", "os", "os_name", "os_version",
        "cpu", "cpu_model", "cpu_freq_ghz", "cpu_logical", "cpu_physical",
        "memory", "memory_gb", "version", "ip", "collected_at", "last_heartbeat_at",
    }):
        op.create_table(
            "device_info",
            sa.Column("rustdesk_id", sa.String(64), primary_key=True),
            sa.Column("hostname", sa.String(128), nullable=False, server_default=""),
            sa.Column("username", sa.String(128), nullable=False, server_default=""),
            sa.Column("os", sa.String(255), nullable=False, server_default=""),
            sa.Column("os_name", sa.String(128), nullable=False, server_default=""),
            sa.Column("os_version", sa.String(255), nullable=False, server_default=""),
            sa.Column("cpu", sa.String(255), nullable=False, server_default=""),
            sa.Column("cpu_model", sa.String(255), nullable=False, server_default=""),
            sa.Column("cpu_freq_ghz", sa.Float(), nullable=True),
            sa.Column("cpu_logical", sa.Integer(), nullable=True),
            sa.Column("cpu_physical", sa.Integer(), nullable=True),
            sa.Column("memory", sa.String(64), nullable=False, server_default=""),
            sa.Column("memory_gb", sa.Float(), nullable=True),
            sa.Column("version", sa.String(32), nullable=False, server_default=""),
            sa.Column("ip", sa.String(64), nullable=False, server_default=""),
            sa.Column("collected_at", sa.DateTime(), nullable=True),
            sa.Column("last_heartbeat_at", sa.DateTime(), nullable=True),
        )
    inspector = inspect(op.get_bind())
    pk_columns = inspector.get_pk_constraint("device_info").get("constrained_columns") or []
    if pk_columns != ["rustdesk_id"]:
        raise RuntimeError("Cannot resume migration 0004: device_info has an unexpected primary key")


def downgrade() -> None:
    op.drop_table("device_info")
    op.drop_index("ix_discovered_devices_online", table_name="discovered_devices")
    op.drop_index("ix_discovered_devices_last_seen", table_name="discovered_devices")
    op.drop_table("discovered_devices")
