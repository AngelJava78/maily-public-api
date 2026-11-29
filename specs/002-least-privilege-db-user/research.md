# Research: Usuario de base de datos sin privilegios

Decisiones técnicas de la feature 002. Formato: decisión, justificación y alternativas descartadas. Las
pruebas citadas se hicieron el 2026-11-28 contra el PostgreSQL 18 desechable de las pruebas (`db-test`),
con el esquema, V19 y R__90 de mailySoft-DB `main`.

## R1. Dónde comprobar: al abrir cada conexión física

- **Decisión**: un oyente del evento `connect` del pool (`event.listens_for(engine.sync_engine,
  "connect")`), registrado en `create_engine`. Corre una vez por conexión física, después de la
  inicialización del dialecto y antes de que la conexión entre al pool o la use una sesión.
- **Justificación**: cubre por igual al catálogo y a `/health/ready` (ambos obtienen la conexión del mismo
  engine) sin tocar Services ni Repositories, y no agrega trabajo por petición (SC-004). Una conexión que no
  pasa nunca llega al pool, así que no hay forma de usarla sin comprobar (FR-005).
- **Alternativas descartadas**: (a) al arrancar: el servicio arranca sin base por diseño (feature 001, R10)
  y un usuario puede cambiar después; (b) en cada petición: una consulta extra por petición sin beneficio;
  (c) solo en `/health/ready`: el catálogo seguiría sirviendo con el usuario equivocado.

## R2. Qué comprobar: una consulta al catálogo del sistema

- **Decisión**: una sola consulta sobre el usuario actual (`current_user`):

  | Motivo | Condición |
  |---|---|
  | `superuser` | `pg_roles.rolsuper` |
  | `createrole`, `createdb`, `replication`, `bypassrls` | `rolcreaterole`, `rolcreatedb`, `rolreplication`, `rolbypassrls` |
  | `owns_objects` | existe un objeto de `pg_class` en `public` con `pg_has_role(relowner, 'USAGE')` (dueño directo o por un rol heredado) |
  | `writes_tables` | existe una tabla (`relkind` `r` o `p`) de `public` con `has_table_privilege(oid, 'INSERT, UPDATE, DELETE, TRUNCATE')` |
  | `creates_in_schema` | `has_schema_privilege('public', 'CREATE')` |

- **Justificación**: las funciones `has_*_privilege` y `pg_has_role` responden por el usuario efectivo,
  incluidos los roles heredados y los predefinidos de escritura global (`pg_write_all_data`, que tiene el
  rol de administración de Azure); las tablas del catálogo del sistema las lee cualquier usuario, así que el
  usuario de solo lectura no necesita nada nuevo de mailySoft-DB (FR-008). Prototipo: `maily_public_api`
  da todo falso; `postgres` todo verdadero; un miembro de `maily_app`, solo `writes_tables`; el dueño de una
  tabla, `owns_objects` y `writes_tables`; con `GRANT CREATE ON SCHEMA public TO PUBLIC`, el usuario de
  solo lectura da `creates_in_schema`.
- **Alternativas descartadas**: `information_schema.table_privileges` (solo muestra concesiones directas o
  a roles «habilitados», no los predefinidos, y es más lenta); comparar el nombre del usuario con
  `maily_public_api` (el nombre es por ambiente y no dice nada de sus privilegios); revisar las 25 columnas
  (eso lo hacen las pruebas de la feature 001 sobre R__90; aquí se busca lo que sobra, no lo que falta).
- **Fuera**: `TEMPORARY` sobre la base, que `PUBLIC` tiene por omisión: las transacciones de solo lectura no
  pueden crear tablas temporales (contrato de permisos de 001). Vistas, secuencias y funciones: el servicio
  no las usa y sus permisos de escritura no alteran datos de las tablas (`USAGE` de secuencias lo excluye
  R__90 para `maily_public_api_reader`).

## R3. Qué hacer al rechazar: cerrar y fallar como base no disponible

- **Decisión**: el oyente cierra la conexión cruda y lanza `PrivilegedDatabaseUserError`. SQLAlchemy no la
  agrega al pool (prototipo: tres intentos rechazados dejan 0 conexiones abiertas en `pg_stat_activity` y el
  pool vacío). `open_connection` (Repositories, feature 001 R5) traduce cualquier falla al obtener la
  conexión a `DatabaseUnavailableError("connection_error")`: el catálogo responde 503
  `service_unavailable` y `/health/ready` 503 con `error: connection_error`.
- **Justificación**: no cambia ningún contrato (FR-003): `connection_error` ya significa «no se obtuvo una
  conexión utilizable», y el contrato común de salud no admite códigos nuevos sin coordinarlo con los demás
  servicios y el Backoffice. Cerrar la conexión explícitamente evita gastar el `CONNECTION LIMIT` del usuario.
  Cada petición vuelve a intentar con una conexión nueva, así que si quien opera corrige los privilegios en
  la base, el servicio se recupera sin reiniciar (historia 1, escenario 6).
- **Alternativas descartadas**: un código nuevo en salud (`privileged_user`): rompe el contrato común;
  seguir sirviendo con una advertencia: deja la puerta pública abierta con privilegios de más; terminar el
  proceso: reinicios en bucle y el servicio no conecta al arrancar.

## R4. Registro del rechazo

- **Decisión**: un evento `ERROR` del logger `src.database.privileges` por cada conexión rechazada:
  `Database connection refused: the database user has privileges beyond the read-only contract (<motivos>)`,
  con los códigos de R2 separados por comas, en el orden de la tabla. Sin usuario, contraseña, host, base ni
  cadena de conexión (FR-004).
- **Justificación**: una línea basta para saber qué corregir (SC-003). El nombre del usuario no hace falta
  (quien opera conoce su `DATABASE_URL`) y la constitución pide no registrar datos de conexión. Mensaje en
  inglés, como los demás registros del servicio.
- **Alternativas descartadas**: registrar solo la primera vez por proceso (esconde que el problema sigue);
  incluir el usuario o la base.

## R5. Sin interruptor

- **Decisión**: la comprobación siempre está activa; no hay variable de entorno para apagarla (FR-007).
- **Justificación**: es un control de seguridad; un interruptor permitiría volver en silencio a la
  situación previa al 2026-11-28. Quien necesite otro usuario en local crea el de solo lectura
  (quickstart de 001, sección 3).

## R6. Pruebas

- **Decisión**:
  - Unitarias (corrida por defecto, sin base): de una fila de la consulta a la lista de motivos (cada
    motivo por separado, todos, ninguno); oyente con una conexión falsa: sin motivos no cierra ni registra;
    con motivos cierra la conexión, registra un solo `ERROR` con los motivos y lanza el error; si la
    consulta falla, cierra la conexión y deja subir la falla.
  - `slow`: con la aplicación real contra `db-test`, como superusuario (la URL de administración de las
    pruebas), como un usuario miembro de `maily_app`, como el dueño de una tabla, y como el usuario de solo
    lectura con `CREATE` concedido a `PUBLIC`: catálogo 503 `service_unavailable`, `/health/ready` 503
    `connection_error`, el motivo en el registro y ninguna credencial; recuperación: el miembro de
    `maily_app` pasa a miembro de `maily_public_api_reader` y la siguiente petición responde 200 con la
    misma aplicación. Los usuarios temporales se crean con contraseña aleatoria y se borran al terminar.
- **Justificación**: la corrida por defecto cubre la lógica en segundos; la consulta real y los efectos HTTP
  solo se prueban de verdad contra PostgreSQL (Principio V).

## R7. Esquema vigente de mailySoft-DB (FR-012)

- **Decisión**: revisadas V19 a V24 (`main` en `297190a`, 2026-11-28). Ninguna cambia las 25 columnas que lee
  el servicio ni sus tipos; detalle en [data-model.md](data-model.md) §2.
- **Justificación**: Principio VI pide reflejar aquí todo cambio de mailySoft-DB que afecte las columnas
  leídas. La suite completa pasa contra ese `main`.
- **Nota**: con la máquina muy cargada (otras bases y contenedores en el mismo Docker), las pruebas de tiempo
  de la feature 001 (`≤ 2 s`) fallan a veces igual con `854ecaa` que con `297190a`; no es un cambio de
  esquema. La puerta se corre con la máquina sin esa carga o se repite.

## R8. Versión

- **Decisión**: 1.1.0 (`src/__init__.py`, `pyproject.toml`, `uv.lock`; OpenAPI e `/info` la toman de ahí).
- **Justificación**: cambia el comportamiento ante una configuración (rechazo de usuarios con privilegios de
  más) sin romper ningún contrato: versión menor.
