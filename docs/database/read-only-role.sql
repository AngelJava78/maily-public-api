-- Usuario LOGIN de maily-public-api (catálogo público de suscripciones), miembro del rol de grupo
-- maily_public_api_reader. Contrato: specs/001-public-subscriptions-catalog/contracts/database-permissions.md.
--
-- Los privilegios no se conceden aquí. mailySoft-DB crea el rol NOLOGIN maily_public_api_reader
-- (migrations/versioned/V19__app_roles_least_privilege.sql) y le concede las 25 columnas que lee este
-- servicio (migrations/repeatable/R__90_grants_app_roles.sql). Este archivo crea solo el usuario con
-- el que se conecta el servicio, con los topes del contrato, que van en el usuario porque
-- CONNECTION LIMIT y ALTER ROLE ... SET no se heredan del rol de grupo. Es lo que pide el README de
-- mailySoft-DB («Crear los usuarios en un ambiente»), con el nombre ya puesto.
--
-- maily-public-api no lo ejecuta en ningún ambiente. Lo aplican las pruebas lentas a su base
-- desechable, después de V19 y R__90, y quien desarrolla a su base local. Corre como el usuario de
-- migraciones (requiere CREATEROLE y ADMIN OPTION sobre maily_public_api_reader, que en PostgreSQL 16
-- o posterior tiene quien aplicó V19) y es idempotente. No contiene contraseña: se asigna en cada
-- ambiente, fuera del repositorio, con `\password maily_public_api` en psql.

DO $$
BEGIN
    IF to_regrole('maily_public_api_reader') IS NULL THEN
        RAISE EXCEPTION 'No existe el rol maily_public_api_reader'
            USING HINT = 'Aplica antes V19 y R__90 de mailySoft-DB.';
    END IF;

    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'maily_public_api') THEN
        CREATE ROLE maily_public_api
            LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS
            CONNECTION LIMIT 12
            IN ROLE maily_public_api_reader;
    ELSIF EXISTS (
        SELECT FROM pg_catalog.pg_roles
        WHERE rolname = 'maily_public_api'
          AND (NOT rolcanlogin OR NOT rolinherit OR rolsuper OR rolcreatedb OR rolcreaterole
               OR rolreplication OR rolbypassrls)
    ) THEN
        RAISE EXCEPTION 'El usuario maily_public_api ya existe con atributos que no le corresponden'
            USING HINT = 'Debe ser LOGIN INHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS.';
    ELSIF EXISTS (
        SELECT FROM pg_catalog.pg_auth_members
        WHERE member = 'maily_public_api'::regrole
          AND roleid <> 'maily_public_api_reader'::regrole
    ) THEN
        RAISE EXCEPTION 'El usuario maily_public_api es miembro de otro rol'
            USING HINT = 'Solo debe ser miembro de maily_public_api_reader.';
    ELSIF NOT pg_catalog.pg_has_role('maily_public_api', 'maily_public_api_reader', 'MEMBER') THEN
        GRANT maily_public_api_reader TO maily_public_api;
    END IF;
END
$$;

-- CONNECTION LIMIT 12 = pool del servicio (5 + 5 de desborde) + 2 de margen, por réplica.
ALTER ROLE maily_public_api CONNECTION LIMIT 12;

-- Topes por omisión; el servicio fija además su propio statement_timeout (3 s) por sesión.
ALTER ROLE maily_public_api SET default_transaction_read_only = on;
ALTER ROLE maily_public_api SET statement_timeout = '5s';
ALTER ROLE maily_public_api SET idle_in_transaction_session_timeout = '10s';
