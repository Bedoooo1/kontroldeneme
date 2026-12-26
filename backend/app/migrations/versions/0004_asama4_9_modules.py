"""Aşama 4-9: APK yönetimi, parçalı dosya, klasör erişimi, bildirim, ekran süresi,
konum geçmişi, geofence, yumuşak kilit, kişiler, çağrı filtresi, uzaktan kilit

Revision ID: 0004
Revises: 0003
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: Union[str, None] = "0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    insp = sa.inspect(op.get_bind())
    existing_tables = set(insp.get_table_names())

    cols = {c["name"] for c in insp.get_columns("devices")}
    with op.batch_alter_table("devices") as b:
        if "sync_paused" not in cols:
            b.add_column(sa.Column("sync_paused", sa.Boolean(), nullable=False, server_default=sa.false()))
        if "lock_requested_at" not in cols:
            b.add_column(sa.Column("lock_requested_at", sa.DateTime(timezone=True), nullable=True))

    file_cols = {c["name"] for c in insp.get_columns("device_files")}
    with op.batch_alter_table("device_files") as b:
        if "storage_path" not in file_cols:
            b.add_column(sa.Column("storage_path", sa.String(500), nullable=True))
        if "sha256" not in file_cols:
            b.add_column(sa.Column("sha256", sa.String(64), nullable=True))
        if "data" in file_cols:
            b.alter_column("data", nullable=True)

    if "device_contacts" not in existing_tables:
        op.create_table(
            "device_contacts",
            sa.Column("device_id", sa.Uuid(), sa.ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("contacts", sa.JSON(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_device_contacts_user_id", "device_contacts", ["user_id"])

    if "device_folders" not in existing_tables:
        op.create_table(
            "device_folders",
            sa.Column("device_id", sa.Uuid(), sa.ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("folder_name", sa.String(200), nullable=False),
            sa.Column("enabled", sa.Boolean(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_device_folders_user_id", "device_folders", ["user_id"])

    if "device_usage" not in existing_tables:
        op.create_table(
            "device_usage",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("device_id", sa.Uuid(), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("date", sa.String(10), nullable=False),
            sa.Column("package", sa.String(255), nullable=False),
            sa.Column("app_name", sa.String(120), nullable=False),
            sa.Column("foreground_ms", sa.BigInteger(), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_device_usage_device_id", "device_usage", ["device_id"])
        op.create_index("ix_device_usage_user_id", "device_usage", ["user_id"])
        op.create_index("ix_usage_device_date", "device_usage", ["device_id", "date"])

    if "device_location_points" not in existing_tables:
        op.create_table(
            "device_location_points",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("device_id", sa.Uuid(), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("lat", sa.Float(), nullable=False),
            sa.Column("lon", sa.Float(), nullable=False),
            sa.Column("accuracy", sa.Float(), nullable=True),
            sa.Column("captured_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_device_location_points_device_id", "device_location_points", ["device_id"])
        op.create_index("ix_device_location_points_user_id", "device_location_points", ["user_id"])
        op.create_index("ix_locpoint_device_ts", "device_location_points", ["device_id", "captured_at"])

    if "device_geofences" not in existing_tables:
        op.create_table(
            "device_geofences",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("device_id", sa.Uuid(), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("lat", sa.Float(), nullable=False),
            sa.Column("lon", sa.Float(), nullable=False),
            sa.Column("radius_m", sa.Integer(), nullable=False),
            sa.Column("notify_enter", sa.Boolean(), nullable=False),
            sa.Column("notify_exit", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_device_geofences_device_id", "device_geofences", ["device_id"])
        op.create_index("ix_device_geofences_user_id", "device_geofences", ["user_id"])

    if "device_lock_rules" not in existing_tables:
        op.create_table(
            "device_lock_rules",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("device_id", sa.Uuid(), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("package", sa.String(255), nullable=False),
            sa.Column("app_name", sa.String(120), nullable=False),
            sa.Column("daily_limit_minutes", sa.Integer(), nullable=True),
            sa.Column("window_start", sa.String(5), nullable=True),
            sa.Column("window_end", sa.String(5), nullable=True),
            sa.Column("enabled", sa.Boolean(), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_device_lock_rules_device_id", "device_lock_rules", ["device_id"])
        op.create_index("ix_device_lock_rules_user_id", "device_lock_rules", ["user_id"])

    if "device_call_rules" not in existing_tables:
        op.create_table(
            "device_call_rules",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("device_id", sa.Uuid(), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("number", sa.String(32), nullable=False),
            sa.Column("action", sa.String(10), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_device_call_rules_device_id", "device_call_rules", ["device_id"])
        op.create_index("ix_device_call_rules_user_id", "device_call_rules", ["user_id"])

    if "device_notifications" not in existing_tables:
        op.create_table(
            "device_notifications",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("device_id", sa.Uuid(), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("app_package", sa.String(255), nullable=False),
            sa.Column("app_label", sa.String(120), nullable=False),
            sa.Column("title", sa.String(200), nullable=True),
            sa.Column("posted_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_device_notifications_device_id", "device_notifications", ["device_id"])
        op.create_index("ix_device_notifications_user_id", "device_notifications", ["user_id"])
        op.create_index("ix_notif_device_ts", "device_notifications", ["device_id", "posted_at"])

    if "device_uploads" not in existing_tables:
        op.create_table(
            "device_uploads",
            sa.Column("id", sa.Uuid(), primary_key=True),
            sa.Column("device_id", sa.Uuid(), sa.ForeignKey("devices.id", ondelete="CASCADE"), nullable=False),
            sa.Column("user_id", sa.Uuid(), nullable=False),
            sa.Column("name", sa.String(200), nullable=False),
            sa.Column("mime", sa.String(127), nullable=False),
            sa.Column("total_size", sa.BigInteger(), nullable=True),
            sa.Column("received_bytes", sa.BigInteger(), nullable=False),
            sa.Column("sha256_expected", sa.String(64), nullable=True),
            sa.Column("storage_path", sa.String(500), nullable=False),
            sa.Column("request_id", sa.Uuid(), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_device_uploads_device_id", "device_uploads", ["device_id"])
        op.create_index("ix_device_uploads_user_id", "device_uploads", ["user_id"])


def downgrade() -> None:
    pass  # Göçler geriye alınmaz; yeni bir sürümle düzeltilir.
