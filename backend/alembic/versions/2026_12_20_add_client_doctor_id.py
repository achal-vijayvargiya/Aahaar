"""add doctor ownership to platform clients

Revision ID: add_client_doctor_id
Revises: add_platform_programs
Create Date: 2026-12-20

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "add_client_doctor_id"
down_revision: Union[str, None] = "add_platform_programs"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    tables = inspector.get_table_names()

    if "platform_users" not in tables:
        op.create_table(
            "platform_users",
            sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
            sa.Column("email", sa.String(), nullable=False),
            sa.Column("username", sa.String(), nullable=False),
            sa.Column("hashed_password", sa.String(), nullable=False),
            sa.Column("full_name", sa.String(), nullable=True),
            sa.Column("role", sa.String(), nullable=True, server_default=sa.text("'doctor'")),
            sa.Column("is_active", sa.Boolean(), nullable=True, server_default=sa.text("true")),
            sa.Column("is_superuser", sa.Boolean(), nullable=True, server_default=sa.text("false")),
            sa.Column("created_at", sa.DateTime(), nullable=True),
            sa.Column("updated_at", sa.DateTime(), nullable=True),
            sa.PrimaryKeyConstraint("id"),
        )
        op.create_index("ix_platform_users_id", "platform_users", ["id"], unique=False)
        op.create_index("ix_platform_users_email", "platform_users", ["email"], unique=True)
        op.create_index("ix_platform_users_username", "platform_users", ["username"], unique=True)

    client_columns = {column["name"] for column in inspector.get_columns("platform_clients")} if "platform_clients" in tables else set()
    if "platform_clients" in tables and "doctor_id" not in client_columns:
        op.add_column(
            "platform_clients",
            sa.Column("doctor_id", postgresql.UUID(as_uuid=True), nullable=True),
        )
        op.create_index("ix_platform_clients_doctor_id", "platform_clients", ["doctor_id"], unique=False)
        op.create_foreign_key(
            "fk_platform_clients_doctor_id",
            "platform_clients",
            "platform_users",
            ["doctor_id"],
            ["id"],
        )


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if "platform_clients" not in inspector.get_table_names():
        return
    client_columns = {column["name"] for column in inspector.get_columns("platform_clients")}
    if "doctor_id" in client_columns:
        op.drop_constraint("fk_platform_clients_doctor_id", "platform_clients", type_="foreignkey")
        op.drop_index("ix_platform_clients_doctor_id", table_name="platform_clients")
        op.drop_column("platform_clients", "doctor_id")
