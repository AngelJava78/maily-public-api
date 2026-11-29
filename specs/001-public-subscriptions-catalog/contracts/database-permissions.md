# Contrato: usuario de base de datos de solo lectura (FR-025, FR-027)

Contrato **consumido**: lo provee mailySoft-DB, no este repositorio. Este servicio nunca crea roles ni
ejecuta DDL. Se elige la opción de referencia por tablas con permisos por columna (research R3).

Desde mailySoft-DB V19 (PR [Quint4n4/mailySoft-DB#12](https://github.com/Quint4n4/mailySoft-DB/pull/12),
integrado el 2026-11-28) el acceso tiene dos partes:

| Qué | Tipo | Dónde se define | Qué tiene |
|---|---|---|---|
| `maily_public_api_reader` | Rol de grupo `NOLOGIN` | mailySoft-DB: `migrations/versioned/V19__app_roles_least_privilege.sql` lo crea y `migrations/repeatable/R__90_grants_app_roles.sql` le concede sus privilegios | `CONNECT` en la base, `USAGE` en `public` y `SELECT` de las 25 columnas de la sección 2 |
| `maily_public_api` | Usuario `LOGIN`, uno por ambiente | Se crea en cada ambiente, fuera de los repositorios ([sección 3](#3-usuario-del-servicio-en-cada-ambiente)); el SQL está en [`docs/database/read-only-role.sql`](../../../docs/database/read-only-role.sql) | Solo la membresía en `maily_public_api_reader` y los topes de conexión |

El servicio se conecta como `maily_public_api` y lee con los privilegios que hereda del rol de grupo.

## 1. Requisito previo de esquema (FR-027)

El esquema de mailySoft-DB MUST tener:

- `subscriptions.clinics_limit integer NOT NULL` (mailySoft-DB V6, desde Alembic 0006 de maily-system-api).
- `subscription_modules (subscription_id integer FK → subscriptions.id, module_key text, PK (subscription_id, module_key))`
  (mailySoft-DB V7, desde Alembic 0007 de maily-system-api).

Ambos están en `main` de mailySoft-DB. R__90 concede columnas de esas tablas, así que en un ambiente
sin V6 y V7 su despliegue falla.

## 2. Privilegios del rol de grupo (mailySoft-DB R__90)

R__90 es la definición completa y repetible: cada vez que se aplica retira todo lo que el rol tenga
sobre las tablas y secuencias de `public` y concede exactamente esto, solo `SELECT` y solo por columna:

| Tabla | Columnas |
|---|---|
| `subscriptions` (16) | `id`, `name`, `description`, `subscription_type_id`, `monthly_price`, `annual_price`, `trial_days`, `other_features`, `consulting_rooms_limit`, `doctors_limit`, `assistants_limit`, `new_patients_per_year_limit`, `clinics_limit`, `status_id`, `self_service`, `created_at` |
| `subscription_types` (2) | `id`, `name` |
| `subscription_modules` (2) | `subscription_id`, `module_key` |
| `modules` (5) | `key`, `name`, `sort_order`, `status_id`, `type_id` |

Las pruebas lentas aplican V19 y R__90 del checkout de mailySoft-DB a su base desechable y comprueban
esta lista exacta (`tests/integration/test_read_only_role.py`): si R__90 deja de conceder una columna
que el servicio lee, o concede una de más, fallan.

Notas para mailySoft-DB:

- El rol de grupo no es miembro de ningún otro rol, no es dueño de nada y no tiene privilegios a nivel
  de tabla, `TRUNCATE`, `REFERENCES`, `TRIGGER`, `MAINTAIN` ni `CREATE` en el esquema. V19 se niega a
  continuar si ya existe con `LOGIN`, `SUPERUSER`, `CREATEDB`, `CREATEROLE`, `REPLICATION` o
  `BYPASSRLS`, o como miembro de otro rol.
- Si el esquema agrega columnas a estas tablas, el servicio **no** las puede leer hasta que se agreguen
  a R__90: es lo esperado (privilegio mínimo). Una columna nueva del contrato exige un cambio en R__90,
  integrado y desplegado antes que la feature que la lee.
- `PUBLIC` conserva por omisión `CONNECT` y `TEMPORARY` sobre la base y `EXECUTE` sobre funciones; en
  PostgreSQL 15 o posterior ya no tiene `CREATE` sobre `public` (R__90 lo retira también en una base
  restaurada de una versión anterior). Las transacciones de solo lectura impiden crear tablas
  temporales. Retirar privilegios a `PUBLIC` afecta a todos los roles y queda fuera de esta feature.

## 3. Usuario del servicio en cada ambiente

El usuario `LOGIN` y su contraseña se crean en cada ambiente, después de desplegar V19 y R__90, como el
usuario de migraciones de ese ambiente (necesita `CREATEROLE` y `ADMIN OPTION` sobre
`maily_public_api_reader`, que en PostgreSQL 16 o posterior tiene quien aplicó V19). Es lo que pide el
README de mailySoft-DB, «Crear los usuarios en un ambiente», con el nombre de este servicio:

```sql
CREATE ROLE maily_public_api LOGIN CONNECTION LIMIT 12 IN ROLE maily_public_api_reader;
ALTER ROLE maily_public_api SET default_transaction_read_only = on;
ALTER ROLE maily_public_api SET statement_timeout = '5s';
ALTER ROLE maily_public_api SET idle_in_transaction_session_timeout = '10s';
\password maily_public_api
```

[`docs/database/read-only-role.sql`](../../../docs/database/read-only-role.sql) es la versión idempotente
de las cuatro sentencias SQL (sin `\password`): crea el usuario si no existe, le agrega la membresía si
le falta y se niega a seguir si el rol de grupo no existe o si el usuario ya existe con otro atributo o
como miembro de otro rol. Lo aplican las pruebas lentas a su base desechable y quien desarrolla a su
base local; el servicio nunca lo ejecuta.

- Los topes van en el usuario porque `CONNECTION LIMIT` y `ALTER ROLE ... SET` no se heredan del rol
  de grupo. `CONNECTION LIMIT 12` = pool del servicio (5 + 5 de desborde, research R4) + 2 de margen
  para operación, por réplica. Si aumentan las réplicas, se ajusta. El servicio fija además su propio
  `statement_timeout` (3 s) por sesión.
- El usuario MUST ser miembro solo de `maily_public_api_reader`: nunca del usuario de migraciones ni de
  un rol de administración del proveedor (`azure_pg_admin`, `rds_superuser`), ni con `CREATEROLE`,
  `CREATEDB` o `BYPASSRLS`. No es dueño de ningún objeto ni recibe privilegios directos.
- `\password` pide la contraseña y envía solo el verificador SCRAM: no queda en el historial de `psql`
  ni en las bitácoras del servidor. La contraseña se guarda solo en el secreto o el `.env` del servicio.

Estado: en Azure dev (`maily_db` en `pgsql-maily-dev-mx`) V19 y R__90 se aplicaron a mano y el usuario
se creó el 2026-11-28; el `.env` del servicio ya lo usa.

Además, el servicio comprueba cada conexión nueva y se niega a usarla si el usuario tiene algo de más
(superusuario, atributos de administración, dueño de objetos, escritura o `CREATE` en `public`): responde
503 y registra el motivo (feature 002,
[connection-privileges.md](../../002-least-privilege-db-user/contracts/connection-privileges.md)).

## 4. Verificación (quien opera, con el usuario de migraciones)

```sql
-- Usuario: rolcanlogin = t, el resto de atributos f, rolconnlimit = 12 y rolconfig con los tres ajustes.
-- Rol de grupo: rolcanlogin = f, el resto f, rolconnlimit = -1, rolconfig vacío.
SELECT rolname, rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls,
       rolconnlimit, rolconfig
FROM pg_catalog.pg_roles WHERE rolname IN ('maily_public_api', 'maily_public_api_reader');

-- El usuario es miembro solo del rol de grupo (exactamente 1 fila: maily_public_api_reader).
SELECT roleid::regrole FROM pg_catalog.pg_auth_members
WHERE member = 'maily_public_api'::regrole;

-- El rol de grupo no es miembro de nada (0 filas).
SELECT roleid::regrole FROM pg_catalog.pg_auth_members
WHERE member = 'maily_public_api_reader'::regrole;

-- Exactamente las 25 columnas de la sección 2, todas SELECT.
SELECT table_name, column_name, privilege_type
FROM information_schema.column_privileges
WHERE grantee = 'maily_public_api_reader'
ORDER BY table_name, column_name;

-- Ningún privilegio a nivel de tabla para ninguno de los dos, ni privilegios directos del usuario (0 filas).
SELECT grantee, table_name, privilege_type
FROM information_schema.table_privileges
WHERE grantee IN ('maily_public_api', 'maily_public_api_reader')
UNION ALL
SELECT grantee, table_name, privilege_type
FROM information_schema.column_privileges
WHERE grantee = 'maily_public_api';
```

Y, conectado **como** `maily_public_api` (SC-004):

```sql
BEGIN READ WRITE;
INSERT INTO public.subscriptions (name) VALUES ('x');           -- ERROR 42501 permission denied
ROLLBACK;
BEGIN READ WRITE;
UPDATE public.subscriptions SET name = name WHERE false;        -- ERROR 42501 permission denied
ROLLBACK;
BEGIN READ WRITE;
DELETE FROM public.subscriptions WHERE false;                   -- ERROR 42501 permission denied
ROLLBACK;
SELECT updated_at FROM public.subscriptions LIMIT 1;            -- ERROR 42501 (columna no concedida)
SELECT 1 FROM public.users LIMIT 1;                             -- ERROR 42501 (tabla no concedida)
SELECT 1 FROM public.audit_events LIMIT 1;                      -- ERROR 42501 (tabla no concedida)
```

## 5. Cadena de conexión del servicio

`DATABASE_URL=postgresql+asyncpg://maily_public_api:<secreto>@<host>:<puerto>/<base>` (más `?ssl=require`
en Azure). Es el único secreto del servicio.
