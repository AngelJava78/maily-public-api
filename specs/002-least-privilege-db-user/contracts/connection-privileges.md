# Contrato: comprobación de privilegios al conectar (FR-001 a FR-008)

Contrato **propio**: lo cumple este servicio y no cambia ningún contrato HTTP. Complementa el contrato de
permisos de la feature 001 ([database-permissions.md](../../001-public-subscriptions-catalog/contracts/database-permissions.md)):
aquel dice qué debe tener el usuario; este, qué hace el servicio si tiene de más.

## 1. Cuándo

Cada vez que el pool abre una conexión física nueva con la base compartida, una sola vez por conexión y
antes de que la use cualquier consulta del servicio (catálogo o `/health/ready`). Las conexiones ya abiertas
no se vuelven a comprobar. No hay variable de entorno para desactivarla.

## 2. Qué rechaza

Cualquiera de los motivos de [data-model.md](../data-model.md) §1: `superuser`, `createrole`, `createdb`,
`replication`, `bypassrls`, `owns_objects`, `writes_tables`, `creates_in_schema`. La consulta solo lee el
catálogo del sistema y la puede ejecutar el usuario de solo lectura sin privilegios adicionales.

## 3. Efectos observables de un rechazo

La conexión se cierra sin usarse y la petición en curso la trata como base de datos no disponible:

- `GET /api/v1/subscriptions` → 503, `Cache-Control: no-store` y el cuerpo del catálogo de errores de la
  feature 001:

  ```json
  {"code": "service_unavailable", "message": "<mensaje genérico de servicio no disponible>"}
  ```

- `GET /health/ready` → 503 con el cuerpo del contrato de salud v1:

  ```json
  {"status": "unavailable", "checks": [{"name": "database", "status": "error", "latency_ms": 7, "error": "connection_error"}]}
  ```

- `GET /health/live` e `/info` no cambian (no consultan la base).
- Registro: un evento de nivel `ERROR`, logger `src.database.privileges`, por conexión rechazada:

  ```text
  Database connection refused: the database user has privileges beyond the read-only contract (superuser, createrole, createdb, replication, bypassrls, owns_objects, writes_tables, creates_in_schema)
  ```

  Entre paréntesis, solo los motivos encontrados, separados por coma y espacio, en el orden de §2. Nunca el
  usuario, la contraseña, el host, la base ni la cadena de conexión.

Si la consulta de comprobación falla (tiempo agotado, conexión perdida u otra falla), la conexión también
se cierra y la falla sube como cualquier falla al obtener la conexión (mismos efectos HTTP; sin el evento
de privilegios).

## 4. Recuperación

La siguiente petición abre una conexión nueva y la comprueba otra vez. Si quien opera retiró en la base
los privilegios de más, la petición se atiende sin reiniciar el servicio. Si el problema es el usuario de
`DATABASE_URL`, se corrige la variable y se reinicia, como cualquier cambio de configuración.
