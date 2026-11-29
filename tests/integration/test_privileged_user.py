"""A user with privileges beyond the read-only contract gets no catalog nor readiness (feature 002). Slow.

The application runs against the disposable database with users the tests create (random password,
dropped at the end): every request answers 503 within the existing contracts, the log names the reason
and no credential, and the service recovers without a restart once the privilege is gone
(specs/002-least-privilege-db-user/contracts/connection-privileges.md).
"""

import logging
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable

import pytest
import pytest_asyncio
from httpx import Response
from sqlalchemy import text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncEngine

from src.database import privileges
from src.main import create_app
from tests.helpers import api_client, make_settings

CATALOG = "/api/v1/subscriptions"
READY = "/health/ready"

CreateUser = Callable[..., Awaitable[str]]


@pytest_asyncio.fixture
async def create_user(admin_engine: AsyncEngine, admin_url: URL) -> AsyncIterator[CreateUser]:
    """Create login users for one test; drop them (and what they own or were granted) afterwards."""
    created: list[str] = []

    async def create(*grants: str) -> str:
        name = f"maily_test_privileged_{secrets.token_hex(4)}"
        password = secrets.token_urlsafe(24)
        async with admin_engine.begin() as connection:
            # token_urlsafe has no quotes; CREATE ROLE takes no parameters.
            await connection.execute(text(f"CREATE ROLE {name} LOGIN PASSWORD '{password}'"))
            for grant in grants:
                await connection.execute(text(grant.format(role=name)))
        created.append(name)
        return admin_url.set(username=name, password=password).render_as_string(hide_password=False)

    yield create

    async with admin_engine.begin() as connection:
        for name in created:
            await connection.execute(text(f"DROP OWNED BY {name}"))
            await connection.execute(text(f"DROP ROLE {name}"))


async def _request_both(database_url: str) -> tuple[Response, Response]:
    app = create_app(make_settings(database_url=database_url))
    try:
        async with api_client(app) as client:
            return await client.get(CATALOG), await client.get(READY)
    finally:
        await app.state.engine.dispose()


def _assert_refused(
    catalog: Response,
    ready: Response,
    caplog: pytest.LogCaptureFixture,
    reason: str,
    database_url: str,
) -> None:
    assert catalog.status_code == 503
    assert catalog.json()["code"] == "service_unavailable"
    assert catalog.headers["cache-control"] == "no-store"
    assert ready.status_code == 503
    assert ready.json()["checks"][0]["error"] == "connection_error"

    refusals = [record for record in caplog.records if record.name == privileges.__name__]
    assert refusals
    assert all(record.levelno == logging.ERROR for record in refusals)
    assert all(reason in record.getMessage() for record in refusals)
    url = make_url(database_url)
    for secret in (url.username, url.password, url.host, url.database):
        assert secret
        assert secret not in caplog.text


async def test_a_superuser_is_refused(admin_url: URL, caplog: pytest.LogCaptureFixture) -> None:
    database_url = admin_url.render_as_string(hide_password=False)

    with caplog.at_level(logging.DEBUG):
        catalog, ready = await _request_both(database_url)

    _assert_refused(catalog, ready, caplog, "superuser", database_url)


@pytest.mark.parametrize(
    "grant",
    ["GRANT maily_app TO {role}", "GRANT pg_write_all_data TO {role}"],
    ids=["member-of-maily_app", "member-of-pg_write_all_data"],
)
async def test_a_user_that_can_write_is_refused(
    create_user: CreateUser, caplog: pytest.LogCaptureFixture, grant: str
) -> None:
    database_url = await create_user(grant)

    with caplog.at_level(logging.DEBUG):
        catalog, ready = await _request_both(database_url)

    _assert_refused(catalog, ready, caplog, "writes_tables", database_url)


async def test_the_owner_of_a_table_is_refused(
    admin_engine: AsyncEngine, create_user: CreateUser, caplog: pytest.LogCaptureFixture
) -> None:
    async with admin_engine.connect() as connection:
        owner = (
            await connection.execute(text("SELECT tableowner FROM pg_tables WHERE tablename = 'genders'"))
        ).scalar_one()
    database_url = await create_user("ALTER TABLE public.genders OWNER TO {role}")
    try:
        with caplog.at_level(logging.DEBUG):
            catalog, ready = await _request_both(database_url)
    finally:
        async with admin_engine.begin() as connection:
            await connection.execute(text(f'ALTER TABLE public.genders OWNER TO "{owner}"'))

    _assert_refused(catalog, ready, caplog, "owns_objects", database_url)


async def test_the_reader_is_refused_while_everyone_can_create_in_the_schema(
    admin_engine: AsyncEngine, database_ready: str, caplog: pytest.LogCaptureFixture
) -> None:
    async with admin_engine.begin() as connection:
        await connection.execute(text("GRANT CREATE ON SCHEMA public TO PUBLIC"))
    try:
        with caplog.at_level(logging.DEBUG):
            catalog, ready = await _request_both(database_ready)
    finally:
        async with admin_engine.begin() as connection:
            await connection.execute(text("REVOKE CREATE ON SCHEMA public FROM PUBLIC"))

    _assert_refused(catalog, ready, caplog, "creates_in_schema", database_ready)


async def test_the_reader_is_accepted(database_ready: str, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        catalog, ready = await _request_both(database_ready)

    assert catalog.status_code == 200
    assert ready.status_code == 200
    assert not [record for record in caplog.records if record.name == privileges.__name__]


async def test_the_service_recovers_without_a_restart(
    admin_engine: AsyncEngine, create_user: CreateUser
) -> None:
    database_url = await create_user("GRANT maily_app TO {role}")
    name = make_url(database_url).username
    app = create_app(make_settings(database_url=database_url))
    try:
        async with api_client(app) as client:
            refused = await client.get(CATALOG)
            async with admin_engine.begin() as connection:
                await connection.execute(text(f"REVOKE maily_app FROM {name}"))
                await connection.execute(text(f"GRANT maily_public_api_reader TO {name}"))
            accepted = await client.get(CATALOG)
    finally:
        await app.state.engine.dispose()

    assert refused.status_code == 503
    assert accepted.status_code == 200
