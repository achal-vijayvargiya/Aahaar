"""
Ensure registration tables and doctor ownership exist.

Creates platform_users when missing, adds platform_clients.doctor_id when missing,
and assigns existing unowned clients to the original doctor account.

Usage:
    python -m app.platform.scripts.ensure_auth_schema
"""
from sqlalchemy import inspect, text

from app.database import engine
from app.platform.data.models.platform_client import PlatformClient  # noqa: F401
from app.platform.data.models.platform_user import PlatformUser  # noqa: F401
from app.database import Base


def ensure_auth_schema() -> None:
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())

    if "platform_users" not in tables:
        PlatformUser.__table__.create(bind=engine, checkfirst=True)
        print("Created platform_users")
    else:
        print("platform_users already exists")

    inspector = inspect(engine)
    if "platform_clients" not in inspector.get_table_names():
        PlatformClient.__table__.create(bind=engine, checkfirst=True)
        print("Created platform_clients")
        return

    client_columns = {column["name"] for column in inspector.get_columns("platform_clients")}
    if "doctor_id" not in client_columns:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE platform_clients ADD COLUMN doctor_id UUID"))
            connection.execute(text("CREATE INDEX IF NOT EXISTS ix_platform_clients_doctor_id ON platform_clients (doctor_id)"))
            connection.execute(
                text(
                    "ALTER TABLE platform_clients "
                    "ADD CONSTRAINT fk_platform_clients_doctor_id "
                    "FOREIGN KEY (doctor_id) REFERENCES platform_users(id)"
                )
            )
        print("Added platform_clients.doctor_id")
    else:
        print("platform_clients.doctor_id already exists")

    with engine.begin() as connection:
        owner = connection.execute(
            text(
                "SELECT id FROM platform_users "
                "WHERE COALESCE(is_superuser, false) = false "
                "ORDER BY created_at ASC NULLS LAST, username ASC "
                "LIMIT 1"
            )
        ).first()
        if owner is None:
            owner = connection.execute(
                text("SELECT id FROM platform_users ORDER BY created_at ASC NULLS LAST, username ASC LIMIT 1")
            ).first()
        if owner is None:
            print("No doctor account found; existing clients remain unassigned")
            return

        result = connection.execute(
            text("UPDATE platform_clients SET doctor_id = :doctor_id WHERE doctor_id IS NULL"),
            {"doctor_id": owner[0]},
        )
        print(f"Assigned {result.rowcount} existing client(s) to the original doctor account")


if __name__ == "__main__":
    # Import Base metadata so related models stay registered.
    _ = Base
    ensure_auth_schema()
