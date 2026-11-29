# Data Model: Usuario de base de datos sin privilegios

Esta feature no agrega tablas, columnas, modelos ORM ni DTOs. Describe el resultado de la comprobación de
privilegios y deja constancia del esquema revisado (FR-012).

## 1. Resultado de la comprobación de una conexión

Una fila por conexión física nueva, leída del catálogo del sistema para `current_user`
([research.md](research.md) R2). Se traduce a una lista ordenada de motivos; vacía = la conexión se usa.

| Motivo (código) | Fuente | Significa |
|---|---|---|
| `superuser` | `pg_roles.rolsuper` | El usuario es superusuario: puede todo, incluido cambiar `session_replication_role` y saltarse los triggers de `audit_events`. |
| `createrole` | `pg_roles.rolcreaterole` | Puede crear roles y administrar los que creó. |
| `createdb` | `pg_roles.rolcreatedb` | Puede crear bases de datos. |
| `replication` | `pg_roles.rolreplication` | Puede iniciar replicación (leer todo el flujo de cambios). |
| `bypassrls` | `pg_roles.rolbypassrls` | Se salta las políticas de seguridad por filas. |
| `owns_objects` | algún objeto de `public` cuyo dueño es el usuario o un rol del que hereda (`pg_has_role(relowner, 'USAGE')`) | Puede alterar, deshabilitar triggers o borrar esos objetos. |
| `writes_tables` | alguna tabla de `public` con `has_table_privilege(..., 'INSERT, UPDATE, DELETE, TRUNCATE')` | Puede cambiar datos (concesión directa, rol heredado o rol predefinido como `pg_write_all_data`). |
| `creates_in_schema` | `has_schema_privilege('public', 'CREATE')` | Puede crear objetos en el esquema (también si se le concedió a `PUBLIC`). |

Reglas:

- El orden de la lista es el de la tabla; los códigos son estables (aparecen en el registro, contrato en
  [contracts/connection-privileges.md](contracts/connection-privileges.md)).
- Un usuario que cumple el contrato de la feature 001 (`maily_public_api`, miembro solo de
  `maily_public_api_reader`) da la lista vacía.
- La comprobación no tiene estado: cada conexión nueva se evalúa de nuevo; una rechazada no se recuerda.

## 2. Esquema de mailySoft-DB revisado (FR-012)

Columnas que lee el servicio (feature 001, [data-model.md](../001-public-subscriptions-catalog/data-model.md)):
16 de `subscriptions`, 2 de `subscription_types`, 2 de `subscription_modules` y 5 de `modules`.

| Migración de mailySoft-DB | Qué cambia en esas cuatro tablas | Efecto en el servicio |
|---|---|---|
| V19 `app_roles_least_privilege` y R__90 `grants_app_roles` | Nada en columnas. Crea `maily_public_api_reader` y le concede exactamente las 25 columnas. | Es el modelo de acceso vigente (historia 2, PR #1). |
| V20 `usuarios_scoped_roles_branches_time_zones` (Alembic 0012–0016 de mailySoft-usuarios) | `modules.parent_module_id integer` (nullable), su llave foránea a `modules(id)`, índice `idx_modules_parent_module_id` y `CHECK (parent_module_id <> id)`. | Ninguno: la columna no se lee ni se concede a `maily_public_api_reader`; el catálogo publica los módulos planos, como antes. |
| V21 `system_api_subscription_periods_charges` (0008–0011 de maily-system-api) | Ninguna columna. Tablas nuevas `subscription_periods`, `subscription_charges` y `clinic_subscription_charges` con llave foránea a `subscriptions`. | Ninguno en lecturas. En las pruebas, el `TRUNCATE ... CASCADE` de la preparación también vacía esas tablas (están vacías). |
| V22 `pacientes_patient_profile_search`, V23 `pagos_resync_source_payment_method`, V24 `pacientes_official_catalogs` | Nada en estas tablas. | Ninguno. |

Comprobado con la suite completa contra mailySoft-DB `main` en `297190a` y otra vez en `734bc27`
(2026-11-28, T012): entre ambos solo cambió `docs/inventario-esquema-solo-azure.md` (V20–V24 ya aplicadas
a mano en Azure dev); el esquema es el mismo.
