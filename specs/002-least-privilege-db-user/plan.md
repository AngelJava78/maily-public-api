# Implementation Plan: Usuario de base de datos sin privilegios

**Branch**: `002-least-privilege-db-user` | **Date**: 2026-11-28 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/002-least-privilege-db-user/spec.md`

**Note**: This template is filled in by the `/speckit-plan` command; its definition describes the execution workflow.

## Summary

Cada conexión física nueva con la base compartida se comprueba una vez, en el evento `connect` del pool de
SQLAlchemy y antes de que el servicio la use: una sola consulta de lectura al catálogo del sistema dice si
el usuario es superusuario, tiene atributos de administración, es dueño (directo o heredado) de algún
objeto de `public`, puede escribir alguna tabla de `public` (incluidos roles heredados y predefinidos) o
puede crear objetos en `public`. Si hay algún privilegio de más, la conexión se cierra, se registra un
error con los motivos (sin credenciales) y se lanza una excepción que la capa de Repositories ya traduce a
«base no disponible»: el catálogo responde 503 `service_unavailable` y `/health/ready` 503
`connection_error`, sin cambiar ningún contrato HTTP. Con el usuario correcto (`maily_public_api`, miembro
de `maily_public_api_reader` de mailySoft-DB V19) nada cambia. Además se registra lo ya entregado del modelo
de acceso V19 (PR #1), se da por resuelta la restricción de despliegue de la feature 001 y se revisa el
esquema vigente de mailySoft-DB (V19–V24). Versión 1.1.0.

## Technical Context

**Language/Version**: Python 3.14

**Primary Dependencies**: las de la feature 001, sin agregar ninguna: FastAPI, SQLAlchemy 2.0.55 async
(evento `connect` del pool y `AdaptedConnection.run_async`) con asyncpg, Pydantic v2. Desarrollo: pytest,
pytest-asyncio, httpx.

**Storage**: base compartida de MailySoft en PostgreSQL 18 (mailySoft-DB). La comprobación lee solo el
catálogo del sistema (`pg_catalog.pg_roles`, `pg_class`, `pg_namespace` y las funciones
`has_table_privilege`, `has_schema_privilege`, `pg_has_role`), legible por cualquier usuario.

**Testing**: unitarias sin base (clasificación de motivos y oyente con una conexión falsa, registro con
`caplog`); `slow` contra el PostgreSQL 18 desechable con V19 y R__90 de mailySoft-DB: superusuario, miembro
de `maily_app`, dueño de una tabla, `CREATE` concedido a `PUBLIC` y recuperación sin reiniciar
([research.md](research.md) R6).

**Target Platform**: contenedor Linux (Railway) y local con Docker Compose, como la feature 001.

**Project Type**: web-service (API REST de solo lectura).

**Performance Goals**: una consulta extra por conexión física nueva (pool de 5 + 5 por réplica); ninguna
por petición (SC-004). En la base de pruebas, la consulta tarda milisegundos.

**Constraints**: sin rutas, campos ni códigos nuevos (contrato común de salud v1 y catálogo de errores de
001); sin privilegios nuevos en mailySoft-DB (FR-008); sin interruptor de configuración (FR-007); ninguna
conexión sin comprobar se usa (FR-005); el registro no lleva usuario, contraseña, host ni cadena de
conexión (FR-004).

**Scale/Scope**: un módulo nuevo en `src/database/`, un cambio de una línea en la creación del engine,
pruebas unitarias y `slow`, y documentación (contrato propio, notas en los contratos de 001, README,
tareas de 001).

## Constitution Check

*GATE: Must pass before Phase 0 research. Re-check after Phase 1 design.*

Constitución v1.0.0. Evaluación inicial y después del diseño (Fase 1): **pasa, sin desviaciones**.

| Principio | Cómo lo cumple el diseño | Estado |
|---|---|---|
| I. Capas | La comprobación es infraestructura de conexión: vive en `src/database/privileges.py` y se registra en `create_engine` (`src/database/session.py`). No importa Services, Repositories ni Routers; los Repositories siguen traduciendo cualquier falla al obtener la conexión (`open_connection`). | ✅ |
| II. ORM y DTOs | Sin cambios en modelos ni DTOs. | ✅ |
| III. Asincronía | La consulta corre sobre la conexión asyncpg con `run_async` dentro del evento del pool (contexto greenlet de SQLAlchemy); nada bloqueante. | ✅ |
| IV. OpenAPI | Sin cambios de rutas, campos ni códigos; el 503 del catálogo ya está documentado. | ✅ |
| V. Pruebas | Unitarias en la corrida por defecto; casos con base real marcados `slow` por el hook existente; la suite completa es la puerta antes de `main` (sin CI: se corre a mano). | ✅ |
| VI. Sin esquema propio | Sin DDL en el servicio: solo lee el catálogo del sistema. Refuerza «el usuario MUST NOT tener otros privilegios ni ser propietario de objetos». Los roles que crean las pruebas viven en la base desechable. | ✅ |
| VII. Idioma | Identificadores, códigos de motivo y mensajes de registro en inglés (como los registros actuales); documentos en español. | ✅ |
| VIII. Acceso público | Ningún secreto en respuestas ni registros; el servicio deja de servir antes que operar con privilegios de dueño. | ✅ |
| IX. Sin integraciones | Ninguna llamada a otras APIs. | ✅ |
| Salud y Monitoreo | `/health/ready` conserva el contrato v1: un usuario rechazado es `connection_error` (no se obtuvo una conexión utilizable). | ✅ |
| Stack y Restricciones | Sin dependencias nuevas. | ✅ |
| Flujo | Sin cambios en mailySoft-DB; la dependencia con V19 ya está declarada (feature 001, PR #1). Puerta: suite completa. | ✅ |

## Project Structure

### Documentation (this feature)

```text
specs/002-least-privilege-db-user/
├── plan.md                           # Este archivo
├── research.md                       # Fase 0: decisiones R1–R8
├── data-model.md                     # Fase 1: motivos de rechazo y esquema revisado (FR-012)
├── quickstart.md                     # Fase 1: validación
├── contracts/
│   └── connection-privileges.md      # Fase 1: la comprobación y sus efectos observables
├── checklists/requirements.md        # /speckit-specify
└── tasks.md                          # Fase 2 (/speckit-tasks)
```

### Source Code (repository root)

```text
src/
├── __init__.py                       # VERSION 1.1.0
└── database/
    ├── privileges.py                 # NUEVO: consulta, motivos, oyente del evento connect
    └── session.py                    # create_engine registra el oyente

tests/
├── unit/
│   └── test_database_privileges.py   # NUEVO: motivos y oyente con conexión falsa (sin base)
└── integration/
    └── test_privileged_user.py       # NUEVO (slow): usuarios con privilegios de más → 503

specs/001-public-subscriptions-catalog/
├── contracts/health-v1.md            # nota: usuario rechazado → connection_error
├── contracts/database-permissions.md # nota: la comprobación al conectar
└── tasks.md                          # excepción de despliegue resuelta (FR-011)

README.md                             # Dependencias con mailySoft-DB: la comprobación
pyproject.toml / uv.lock              # versión 1.1.0
```

**Structure Decision**: un solo proyecto (el de la feature 001). La comprobación pertenece a
`src/database/` porque actúa sobre la conexión antes de que exista una sesión o un Repository; así cubre
por igual al catálogo y a `/health/ready` sin tocar sus capas superiores.

## Complexity Tracking

Sin desviaciones de la constitución.
