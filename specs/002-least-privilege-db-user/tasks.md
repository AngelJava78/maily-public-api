---
description: "Task list for feature 002: usuario de base de datos sin privilegios"
---

# Tasks: Usuario de base de datos sin privilegios

**Input**: Design documents from `/specs/002-least-privilege-db-user/`

**Prerequisites**: plan.md, spec.md, research.md, data-model.md, contracts/connection-privileges.md, quickstart.md

**Tests**: obligatorias por la constitución (Principio V): unitarias en la corrida por defecto y `slow`
contra PostgreSQL 18 real. Se escriben antes que el código que prueban.

**Organization**: por historia de usuario. La historia 2 ya se entregó en el PR
AngelJava78/maily-public-api#1 (commit `b09b272`, integrado el 2026-11-28 en `5d59300`); sus tareas se
registran como hechas.

## Format: `[ID] [P?] [Story] Description`

- **[P]**: se puede hacer en paralelo (archivos distintos, sin dependencias pendientes)
- **[Story]**: historia de usuario (US1, US2, US3)

## Phase 1: Setup

- [X] T001 Subir la versión a 1.1.0 en `src/__init__.py` (`VERSION`), `pyproject.toml` y `uv.lock` (research R8; OpenAPI e `/info` la toman de `VERSION`)

---

## Phase 2: Foundational

Sin tareas: la feature usa la estructura, el engine y la traducción de fallas de la feature 001
(`src/database/session.py`, `src/repositories/errors.py`).

---

## Phase 3: User Story 1 - El servicio se niega a operar con un usuario con privilegios de más (Priority: P1) 🎯 MVP

**Goal**: cada conexión física nueva se comprueba antes de usarse; con privilegios de más se cierra, se
registra el motivo y la petición responde 503 (catálogo) o 503 `connection_error` (readiness).

**Independent Test**: `uv run pytest tests/unit/test_database_privileges.py` (sin base) y
`uv run pytest -m slow tests/integration/test_privileged_user.py` (con `db-test`).

### Tests for User Story 1

- [X] T002 [P] [US1] Escribir `tests/unit/test_database_privileges.py`: `privilege_violations` devuelve cada motivo solo (`superuser`, `createrole`, `createdb`, `replication`, `bypassrls`, `owns_objects`, `writes_tables`, `creates_in_schema`), todos en ese orden y ninguno; el oyente con una conexión falsa (con `run_async` y `close`): sin motivos no cierra ni registra; con motivos cierra, registra un solo `ERROR` del logger `src.database.privileges` con el texto exacto del contrato (`Database connection refused: the database user has privileges beyond the read-only contract (<motivos>)`) y lanza `PrivilegedDatabaseUserError`; si la consulta falla, cierra y deja subir la falla
- [X] T003 [P] [US1] Escribir `tests/integration/test_privileged_user.py` (`slow`): con `create_app` y `DATABASE_URL` de (a) la URL de administración (superusuario), (b) un usuario temporal miembro de `maily_app`, (c) uno miembro de `pg_write_all_data`, (d) uno dueño de `genders` y (e) `maily_public_api` con `CREATE` en `public` concedido a `PUBLIC`: `GET /api/v1/subscriptions` → 503 `service_unavailable` con `Cache-Control: no-store`, `GET /health/ready` → 503 con `error: connection_error`, el registro nombra el motivo esperado y no contiene el usuario, la contraseña, el host ni la base; recuperación: (b) pasa de `maily_app` a `maily_public_api_reader` y la siguiente petición de la misma aplicación responde 200. Usuarios con contraseña aleatoria, borrados y permisos restaurados al terminar

### Implementation for User Story 1

- [X] T004 [US1] Crear `src/database/privileges.py`: la consulta de data-model.md §1 sobre `current_user` (solo `pg_catalog`), `REASONS` en el orden del contrato, `privilege_violations(row) -> list[str]`, `PrivilegedDatabaseUserError` y el oyente `refuse_privileged_connection(dbapi_connection, connection_record)` (consulta con `run_async`; cierra la conexión ante motivos o falla; registra el `ERROR` solo ante motivos)
- [X] T005 [US1] En `src/database/session.py`, registrar el oyente en el evento `connect` de `engine.sync_engine` dentro de `create_engine` y actualizar el docstring del módulo (la comprobación como capa adicional)
- [X] T006 [US1] Correr T002 (corrida por defecto) y T003 (`slow`) en verde; comprobar que las pruebas existentes de la feature 001 siguen en verde (SC-002)

**Checkpoint**: la historia 1 funciona sola: con el usuario correcto nada cambia; con uno privilegiado, 503.

---

## Phase 4: User Story 2 - Crear y verificar el usuario con el modelo vigente de mailySoft-DB (Priority: P2)

**Goal**: usuario LOGIN por ambiente, miembro solo de `maily_public_api_reader` (mailySoft-DB V19 y R__90),
documentado y verificado por las pruebas con los permisos reales.

**Independent Test**: `uv run pytest -m slow tests/integration/test_read_only_role.py`.

- [X] T007 [US2] Contrato `specs/001-public-subscriptions-catalog/contracts/database-permissions.md`: rol de grupo + usuario LOGIN, las 25 columnas de R__90, creación por ambiente y verificación con `grantee = 'maily_public_api_reader'` (PR #1, `b09b272`)
- [X] T008 [P] [US2] `docs/database/read-only-role.sql`: solo el usuario LOGIN, idempotente, con guardas (PR #1)
- [X] T009 [P] [US2] `tests/integration/conftest.py` aplica V19 y R__90 de mailySoft-DB; `tests/integration/test_read_only_role.py` revisa usuario y grupo por separado; `tests/integration/test_database_failures.py` revoca al grupo (PR #1)
- [X] T010 [US2] `README.md`, `specs/001-public-subscriptions-catalog/quickstart.md`, `research.md` (R3, R11, R13) y `plan.md` de la feature 001 al día (PR #1)

**Checkpoint**: entregada; las pruebas de T009 siguen en verde (T016).

---

## Phase 5: User Story 3 - Saber si el servicio se puede desplegar contra el esquema vigente (Priority: P3)

**Goal**: la restricción de despliegue de la feature 001 queda resuelta y el esquema vigente de
mailySoft-DB, revisado.

**Independent Test**: leer la nota de T011 y correr la suite completa contra mailySoft-DB `main` (T016).

- [X] T011 [US3] En `specs/001-public-subscriptions-catalog/tasks.md`, marcar como resuelta la «Excepción registrada (2026-11-01)»: fecha 2026-11-28 y evidencia (mailySoft-DB `main` con V6, V7 y V19; Azure dev con V6, V7, V19, R__90 y el usuario `maily_public_api`; PR #1 de este repositorio)
- [X] T012 [US3] Volver a revisar `specs/002-least-privilege-db-user/data-model.md` §2 contra mailySoft-DB `origin/main` al implementar (si avanzó de `297190a`, agregar las migraciones nuevas que toquen `subscriptions`, `subscription_types`, `subscription_modules` o `modules`)

**Checkpoint**: documentación de despliegue al día.

---

## Phase 6: Polish & Cross-Cutting Concerns

- [X] T013 [P] En `specs/001-public-subscriptions-catalog/contracts/health-v1.md`, nota en `/health/ready`: una conexión cuyo usuario tiene privilegios de más se rechaza al abrirse y se reporta como `connection_error` (enlace a `specs/002-least-privilege-db-user/contracts/connection-privileges.md`)
- [X] T014 [P] En `specs/001-public-subscriptions-catalog/contracts/database-permissions.md`, nota de que el servicio comprueba al conectar que el usuario no tiene privilegios de más (enlace al contrato de la feature 002)
- [X] T015 [P] En `README.md`, sección «Dependencias con mailySoft-DB»: la comprobación al conectar y su efecto (503, registro)
- [X] T017 En `docker-compose.yml`, `init: true` en `db-test`: con la máquina cargada, el healthcheck `pg_isready` cortado por su timeout quedaba huérfano bajo PostgreSQL (PID 1 del contenedor) y, al salir con código 2, el servidor se reiniciaba a mitad de la suite («untracked child process ... exited with exit code 2»). Encontrado al correr T016
- [X] T016 Puerta antes de `main` (Principio V, sin CI): `docker compose --profile test up -d db-test` y `uv run pytest -m ""` en verde contra mailySoft-DB `main`; registrar aquí el resultado (SC-002, SC-005). Resultado (2026-11-28): **174 en verde** (143 por defecto + 31 `slow`) en 81 s, con mailySoft-DB `main` en `734bc27` y `db-test` con `init: true`. Antes, con la máquina sin memoria (0,04–0,3 GB libres de 7,8 GB), dos corridas fallaron solo en pruebas de tiempo de la feature 001 y de readiness (límites de 2–3 s; al repetirlas pasaron) y otras dos por el reinicio del servidor que corrige T017

---

## Dependencies & Execution Order

### Phase Dependencies

- **Setup (T001)**: sin dependencias.
- **US1 (T002–T006)**: T002 y T003 antes de T004–T005 (pruebas primero); T006 al final.
- **US2 (T007–T010)**: hecha.
- **US3 (T011–T012)**: independientes de US1.
- **Polish (T013–T016)**: T013–T015 después de T004 (describen su comportamiento); T016 al final de todo.

### Parallel Opportunities

- T002 y T003 (archivos de prueba distintos).
- T011, T012, T013, T014 y T015 (documentos distintos), en cuanto T004 fija el comportamiento.

## Parallel Example: User Story 1

```text
Task: "Pruebas unitarias en tests/unit/test_database_privileges.py"
Task: "Pruebas slow en tests/integration/test_privileged_user.py"
```

## Implementation Strategy

### MVP First (User Story 1)

1. T001.
2. T002 y T003 (fallan: el módulo no existe).
3. T004 y T005.
4. T006: en verde. La historia 1 ya protege el servicio.

### Incremental Delivery

1. US1 → MVP (comportamiento nuevo).
2. US3 → documentación de despliegue.
3. Polish → contratos de 001 y README; T016 como puerta antes de integrar.

## Notes

- Ninguna tarea cambia mailySoft-DB, Azure ni ningún `.env`.
- Los usuarios temporales de T003 viven solo en la base desechable de las pruebas.
