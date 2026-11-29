"""Refuse a database connection whose user has privileges beyond the read-only contract (feature 002).

`refuse_privileged_connection` listens to the pool's `connect` event (`create_engine`), so it runs once per
new physical connection and before any query of the service uses it. One query over the system catalog
(readable by any user) tells whether the user is a superuser, has an administration attribute, owns an
object of `public` (directly or through a role it inherits), can write a table of `public` (granted,
inherited or through a predefined role such as `pg_write_all_data`) or can create in `public`. If any
holds, the connection is closed, an error naming the reasons is logged (never the user, password, host or
database) and the exception makes the request fail as "database not available" (`open_connection`): the
catalog answers 503 and `/health/ready` reports `connection_error`
(specs/002-least-privilege-db-user/contracts/connection-privileges.md). There is no switch to turn it off.
"""

import logging
from collections.abc import Mapping
from typing import Any

logger = logging.getLogger(__name__)

# The reasons, in the order the contract lists them; each one is a column of PRIVILEGES_QUERY.
REASONS = (
    "superuser",
    "createrole",
    "createdb",
    "replication",
    "bypassrls",
    "owns_objects",
    "writes_tables",
    "creates_in_schema",
)

PRIVILEGES_QUERY = """
SELECT
    r.rolsuper AS superuser,
    r.rolcreaterole AS createrole,
    r.rolcreatedb AS createdb,
    r.rolreplication AS replication,
    r.rolbypassrls AS bypassrls,
    EXISTS (
        SELECT FROM pg_catalog.pg_class AS c
        JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND pg_catalog.pg_has_role(c.relowner, 'USAGE')
    ) AS owns_objects,
    EXISTS (
        SELECT FROM pg_catalog.pg_class AS c
        JOIN pg_catalog.pg_namespace AS n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p')
          AND pg_catalog.has_table_privilege(c.oid, 'INSERT, UPDATE, DELETE, TRUNCATE')
    ) AS writes_tables,
    pg_catalog.has_schema_privilege('public', 'CREATE') AS creates_in_schema
FROM pg_catalog.pg_roles AS r
WHERE r.rolname = current_user
"""


class PrivilegedDatabaseUserError(Exception):
    """The database user can do more than read the catalog: the connection is not used."""

    def __init__(self, reasons: list[str]) -> None:
        super().__init__(f"the database user has privileges beyond the read-only contract ({', '.join(reasons)})")
        self.reasons = reasons


def privilege_violations(row: Mapping[str, Any]) -> list[str]:
    """The reasons that hold for one row of PRIVILEGES_QUERY, in contract order (empty: read-only)."""
    return [reason for reason in REASONS if row[reason]]


def _close_quietly(dbapi_connection: Any) -> None:
    try:
        dbapi_connection.close()
    except Exception:
        logger.debug("Closing a refused database connection failed", exc_info=True)


def refuse_privileged_connection(dbapi_connection: Any, connection_record: Any) -> None:
    """Listener of the pool's `connect` event; a connection that is not checked is never used."""
    try:
        row = dbapi_connection.run_async(lambda connection: connection.fetchrow(PRIVILEGES_QUERY))
        reasons = privilege_violations(row)
    except BaseException:
        _close_quietly(dbapi_connection)
        raise
    if reasons:
        _close_quietly(dbapi_connection)
        logger.error(
            "Database connection refused: the database user has privileges beyond the read-only contract (%s)",
            ", ".join(reasons),
        )
        raise PrivilegedDatabaseUserError(reasons)
