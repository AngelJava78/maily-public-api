"""The read-only user cannot write (SC-004) and only reads what it was granted (FR-025). Slow.

The grants belong to the group role `maily_public_api_reader` (mailySoft-DB V19 and R__90); the
service connects as the login user `maily_public_api`, its only member
(contracts/database-permissions.md).
"""

from collections.abc import AsyncIterator

import asyncpg
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

ROLE = "maily_public_api"
GROUP = "maily_public_api_reader"
GRANTED_COLUMNS = {
    "subscriptions": {
        "id",
        "name",
        "description",
        "subscription_type_id",
        "monthly_price",
        "annual_price",
        "trial_days",
        "other_features",
        "consulting_rooms_limit",
        "doctors_limit",
        "assistants_limit",
        "new_patients_per_year_limit",
        "clinics_limit",
        "status_id",
        "self_service",
        "created_at",
    },
    "subscription_types": {"id", "name"},
    "subscription_modules": {"subscription_id", "module_key"},
    "modules": {"key", "name", "sort_order", "status_id", "type_id"},
}


@pytest_asyncio.fixture
async def as_reader(database_ready: str) -> AsyncIterator[asyncpg.Connection]:
    dsn = make_url(database_ready).set(drivername="postgresql").render_as_string(hide_password=False)
    connection = await asyncpg.connect(dsn)
    yield connection
    await connection.close()


@pytest.mark.parametrize(
    "statement",
    [
        "INSERT INTO subscriptions (name) VALUES ('x')",
        "UPDATE subscriptions SET name = name WHERE false",
        "DELETE FROM subscriptions WHERE false",
        "INSERT INTO modules (key, name, type_id) VALUES ('x', 'x', 2)",
        "TRUNCATE subscription_modules",
    ],
)
async def test_writes_are_rejected_even_in_a_read_write_transaction(
    as_reader: asyncpg.Connection, statement: str
) -> None:
    await as_reader.execute("BEGIN READ WRITE")
    try:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await as_reader.execute(statement)
    finally:
        await as_reader.execute("ROLLBACK")


@pytest.mark.parametrize(
    "query",
    [
        "SELECT updated_at FROM subscriptions",
        "SELECT 1 FROM subscription_statuses",
        "SELECT id FROM modules",
        "SELECT 1 FROM audit_events",
    ],
)
async def test_what_was_not_granted_cannot_be_read(as_reader: asyncpg.Connection, query: str) -> None:
    with pytest.raises(asyncpg.InsufficientPrivilegeError):
        await as_reader.fetch(query)


async def test_transactions_are_read_only_by_default(as_reader: asyncpg.Connection) -> None:
    assert await as_reader.fetchval("SHOW default_transaction_read_only") == "on"


async def _role(connection: AsyncConnection, name: str) -> tuple:
    return tuple(
        (
            await connection.execute(
                text(
                    "SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolreplication,"
                    " rolbypassrls, rolconnlimit, rolconfig FROM pg_roles WHERE rolname = :role"
                ),
                {"role": name},
            )
        ).one()
    )


async def _memberships(connection: AsyncConnection, name: str) -> list[str]:
    result = await connection.execute(
        text(
            "SELECT CAST(roleid AS regrole)::text FROM pg_auth_members"
            " WHERE member = CAST(:role AS regrole)"
        ),
        {"role": name},
    )
    return list(result.scalars())


async def _column_grants(connection: AsyncConnection, name: str) -> list[tuple[str, str, str]]:
    result = await connection.execute(
        text(
            "SELECT table_name, column_name, privilege_type"
            " FROM information_schema.column_privileges WHERE grantee = :role"
        ),
        {"role": name},
    )
    return [tuple(row) for row in result]


async def _table_grants(connection: AsyncConnection, name: str) -> int:
    result = await connection.execute(
        text("SELECT count(*) FROM information_schema.table_privileges WHERE grantee = :role"),
        {"role": name},
    )
    return result.scalar_one()


async def test_the_login_user_is_only_a_member_of_the_group(admin_engine: AsyncEngine) -> None:
    async with admin_engine.connect() as connection:
        role = await _role(connection, ROLE)
        memberships = await _memberships(connection, ROLE)
        direct_columns = await _column_grants(connection, ROLE)
        direct_tables = await _table_grants(connection, ROLE)

    *attributes, settings = role
    assert tuple(attributes) == (True, False, False, False, False, False, 12)
    assert set(settings) == {
        "default_transaction_read_only=on",
        "statement_timeout=5s",
        "idle_in_transaction_session_timeout=10s",
    }
    assert memberships == [GROUP]
    assert direct_columns == []
    assert direct_tables == 0


async def test_the_group_has_only_the_granted_columns(admin_engine: AsyncEngine) -> None:
    async with admin_engine.connect() as connection:
        role = await _role(connection, GROUP)
        memberships = await _memberships(connection, GROUP)
        grants = await _column_grants(connection, GROUP)
        table_grants = await _table_grants(connection, GROUP)

    assert role == (False, False, False, False, False, False, -1, None)
    assert memberships == []
    assert len(grants) == 25
    assert {privilege for _, _, privilege in grants} == {"SELECT"}
    granted: dict[str, set[str]] = {}
    for table, column, _ in grants:
        granted.setdefault(table, set()).add(column)
    assert granted == GRANTED_COLUMNS
    assert table_grants == 0
