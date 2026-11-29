"""A connection whose user has privileges beyond the read-only contract is refused (feature 002).

The classification of the check's row and the listener, with a fake connection: no database needed. The
real query runs in tests/integration/test_privileged_user.py.
"""

import logging
import re
from typing import Any

import pytest
from sqlalchemy import event

from src.database import privileges
from src.database.privileges import (
    PRIVILEGES_QUERY,
    REASONS,
    PrivilegedDatabaseUserError,
    privilege_violations,
    refuse_privileged_connection,
)
from src.database.session import create_engine
from tests.helpers import make_settings

CONTRACT_ORDER = (
    "superuser",
    "createrole",
    "createdb",
    "replication",
    "bypassrls",
    "owns_objects",
    "writes_tables",
    "creates_in_schema",
)


def row(*granted: str) -> dict[str, bool]:
    return {reason: reason in granted for reason in REASONS}


class FakeConnection:
    """The adapted DBAPI connection of the `connect` event: `run_async` over a raw driver connection."""

    def __init__(self, result: dict[str, bool] | None = None, error: Exception | None = None) -> None:
        self.result = result
        self.error = error
        self.queries: list[str] = []
        self.closed = False

    async def fetchrow(self, query: str) -> dict[str, bool] | None:
        self.queries.append(query)
        if self.error is not None:
            raise self.error
        return self.result

    def run_async(self, fn: Any) -> Any:
        coroutine = fn(self)
        try:
            coroutine.send(None)
        except StopIteration as done:
            return done.value
        raise AssertionError("the fake driver never suspends")

    def close(self) -> None:
        self.closed = True


def refusals(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.name == privileges.__name__]


def test_the_reasons_follow_the_contract_order() -> None:
    assert REASONS == CONTRACT_ORDER


@pytest.mark.parametrize("reason", CONTRACT_ORDER)
def test_each_privilege_is_a_reason_of_its_own(reason: str) -> None:
    assert privilege_violations(row(reason)) == [reason]


def test_every_reason_is_reported_in_order() -> None:
    assert privilege_violations(row(*reversed(CONTRACT_ORDER))) == list(CONTRACT_ORDER)


def test_a_read_only_user_has_no_reasons() -> None:
    assert privilege_violations(row()) == []


def test_the_query_only_reads_the_system_catalog() -> None:
    query = " ".join(PRIVILEGES_QUERY.split())
    sources = re.findall(r"\b(?:FROM|JOIN)\s+([\w.]+)", query)

    assert query.startswith("SELECT ")
    assert ";" not in query
    assert "current_user" in query
    assert sources
    assert all(source.startswith("pg_catalog.") for source in sources)


def test_a_read_only_connection_is_kept(caplog: pytest.LogCaptureFixture) -> None:
    connection = FakeConnection(row())

    with caplog.at_level(logging.DEBUG):
        refuse_privileged_connection(connection, None)

    assert connection.queries == [PRIVILEGES_QUERY]
    assert not connection.closed
    assert refusals(caplog) == []


def test_a_privileged_connection_is_closed_logged_and_refused(caplog: pytest.LogCaptureFixture) -> None:
    connection = FakeConnection(row("writes_tables", "superuser"))

    with caplog.at_level(logging.DEBUG), pytest.raises(PrivilegedDatabaseUserError) as refused:
        refuse_privileged_connection(connection, None)

    assert connection.closed
    assert refused.value.reasons == ["superuser", "writes_tables"]
    records = refusals(caplog)
    assert len(records) == 1
    assert records[0].levelno == logging.ERROR
    assert records[0].getMessage() == (
        "Database connection refused: the database user has privileges beyond the read-only contract "
        "(superuser, writes_tables)"
    )


def test_a_failed_check_closes_the_connection_and_rises(caplog: pytest.LogCaptureFixture) -> None:
    connection = FakeConnection(error=OSError("connection lost"))

    with caplog.at_level(logging.DEBUG), pytest.raises(OSError):
        refuse_privileged_connection(connection, None)

    assert connection.closed
    assert refusals(caplog) == []


def test_a_close_that_fails_does_not_hide_the_refusal() -> None:
    connection = FakeConnection(row("superuser"))

    def broken_close() -> None:
        raise OSError("already gone")

    connection.close = broken_close  # type: ignore[method-assign]

    with pytest.raises(PrivilegedDatabaseUserError):
        refuse_privileged_connection(connection, None)


def test_the_engine_checks_every_new_connection() -> None:
    engine = create_engine(make_settings())

    assert event.contains(engine.sync_engine, "connect", refuse_privileged_connection)
