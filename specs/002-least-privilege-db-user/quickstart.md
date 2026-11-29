# Quickstart: validar la comprobación de privilegios

Guía de validación de la feature 002. Comandos desde la raíz del repositorio.

## 1. Corrida por defecto (sin PostgreSQL)

```sh
uv sync
uv run pytest
```

Esperado: todo en verde, incluidas las pruebas unitarias de `tests/unit/test_database_privileges.py`
(motivos y oyente con una conexión falsa).

## 2. Suite completa (puerta antes de `main`)

Requiere un checkout de mailySoft-DB con V19 (`../mailySoft-DB` en `main`, o `MAILYSOFT_DB_DIR`).

```sh
docker compose --profile test up -d db-test     # esperar a que esté healthy
uv run pytest -m ""
docker compose --profile test down
```

Esperado: todo en verde. `tests/integration/test_privileged_user.py` demuestra, con la aplicación real, que
un superusuario, un miembro de `maily_app` o de `pg_write_all_data`, el dueño de una tabla y el usuario de
solo lectura con `CREATE` concedido a `PUBLIC` reciben 503 en el catálogo y en `/health/ready`, que el
registro nombra el motivo sin credenciales, y que al quitar el privilegio la siguiente petición responde 200.
Las pruebas de la feature 001 siguen pasando conectadas como el usuario de solo lectura (SC-002).

Si la máquina está muy cargada, las pruebas de tiempo de la feature 001 (`≤ 2 s`) pueden fallar; se repite
la corrida ([research.md](research.md) R7).

## 3. A mano, contra la base local

Con la base local de mailySoft-DB levantada y el usuario de solo lectura creado (quickstart de la feature
001, sección 3):

| # | Paso | Resultado esperado | Requisito |
|---|---|---|---|
| 1 | `DATABASE_URL` con `maily_public_api`; `GET /api/v1/subscriptions` y `GET /health/ready` | 200 como antes | FR-006 |
| 2 | `DATABASE_URL` con el superusuario de la base local (`maily_local`); reiniciar; las mismas dos rutas | 503 `service_unavailable` y 503 `connection_error` | FR-003 |
| 3 | Revisar la consola del servicio después del paso 2 | `Database connection refused: ... (superuser, ...)` sin usuario ni contraseña | FR-004 |
| 4 | Volver a `maily_public_api` y reiniciar | 200 | — |

En Azure dev no hay nada que hacer: el usuario `maily_public_api` cumple el contrato y la comprobación no
encuentra motivos.
