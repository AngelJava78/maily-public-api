# Feature Specification: Usuario de base de datos sin privilegios

**Feature Branch**: `002-least-privilege-db-user`

**Created**: 2026-11-28

**Status**: Draft

**Input**: User description: "Ejecuta el ciclo completo /speckit-specify, /speckit-plan, /speckit-tasks y
/speckit-implement. No me hagas preguntas. Si hay dudas, usa la opción recomendada." (La petición no trae
una descripción propia; se toma la del trabajo en curso en este repositorio: la remediación de la
NOM-024-SSA3-2012 por la que, desde el 2026-11-28, ningún servicio de MailySoft se conecta a la base
compartida como el dueño de las tablas. mailySoft-DB V19 creó el rol de grupo de solo lectura de este
servicio y la documentación y las pruebas ya se ajustaron (PR AngelJava78/maily-public-api#1). Falta que
el propio servicio garantice que nunca opera con un usuario que tenga más privilegios que esos.)

## User Scenarios & Testing *(mandatory)*

### User Story 1 - El servicio se niega a operar con un usuario con privilegios de más (Priority: P1)

Quien opera MailySoft configura, por error, la conexión de este servicio con un usuario que puede escribir
o alterar la base compartida: el dueño de las tablas (como ocurrió hasta el 2026-11-28), un superusuario o
el usuario de otro servicio que sí escribe. El servicio se niega a usar esa conexión: el catálogo público
responde «servicio no disponible» con el formato de error común, la verificación de disponibilidad
(readiness) lo reporta como no listo, y el registro del servicio dice qué privilegio sobra, sin mostrar
credenciales. Con el usuario correcto nada cambia.

**Why this priority**: El servicio es público y no exige autenticación. Si alguien lograra ejecutar algo a
través de él con un usuario dueño de las tablas, podría alterar los datos o deshabilitar la protección de
solo inserción de la bitácora de auditoría (no repudio, NOM-024). Hasta el 2026-11-28 el servicio funcionó
con el dueño de las tablas sin que nada lo señalara: los permisos correctos dependen de una configuración
por ambiente que se puede equivocar, y hoy el error pasa inadvertido.

**Independent Test**: Con la base desechable de las pruebas, crear el servicio con (a) el usuario de solo
lectura, (b) un superusuario y (c) un usuario que puede escribir tablas. Con (a) el catálogo y readiness
responden como hoy; con (b) y (c) ambos responden 503 y el registro nombra el privilegio que sobra.

**Acceptance Scenarios**:

1. **Given** el servicio conectado con el usuario de solo lectura del contrato, **When** se consulta el
   catálogo y la verificación de disponibilidad, **Then** ambos responden 200 con el mismo contenido que
   antes de esta feature.
2. **Given** el servicio conectado con un superusuario, **When** se consulta el catálogo, **Then** la
   respuesta es 503 `service_unavailable` con el mensaje genérico, y ninguna consulta del catálogo se
   ejecutó con esa conexión.
3. **Given** el servicio conectado con el dueño de las tablas (o un miembro de un rol dueño), **When** se
   consulta la verificación de disponibilidad, **Then** la respuesta es 503 con el chequeo `database` en
   error `connection_error`.
4. **Given** el servicio conectado con un usuario que puede insertar, modificar, borrar o vaciar alguna
   tabla (por ejemplo, el de un servicio que escribe), **When** se consulta el catálogo, **Then** la
   respuesta es 503 `service_unavailable`.
5. **Given** cualquiera de los casos 2 a 4, **When** se revisa el registro del servicio, **Then** hay un
   evento de error que nombra los privilegios que sobran y no contiene el usuario, la contraseña, el host
   ni la cadena de conexión.
6. **Given** un usuario rechazado al que quien opera le retira en la base los privilegios de más, **When**
   llega la siguiente petición, **Then** se atiende con normalidad sin reiniciar el servicio.

---

### User Story 2 - Crear y verificar el usuario con el modelo vigente de mailySoft-DB (Priority: P2)

Quien opera un ambiente crea el usuario del servicio como miembro del rol de grupo de solo lectura que
provee mailySoft-DB (V19) y comprueba, con consultas documentadas, que tiene exactamente lo que el contrato
pide: 25 columnas de lectura heredadas del rol de grupo, una sola membresía, ningún privilegio directo y
los topes de conexión y de tiempo. Las pruebas con base real aplican los permisos que despliega
mailySoft-DB y no una copia, así que una diferencia entre lo que concede mailySoft-DB y lo que lee el
servicio falla en las pruebas y no en producción.

**Why this priority**: Es la base de la historia 1 (define cuál es el usuario correcto). Ya está entregada
(PR AngelJava78/maily-public-api#1, integrado el 2026-11-28); se incluye para que esta especificación
describa completo el modelo de acceso y lo que lo defiende.

**Independent Test**: En una base con mailySoft-DB V19 y R__90, seguir la sección 3 del contrato de
permisos para crear el usuario y correr las consultas de la sección 4: dan exactamente los resultados
esperados. La suite completa de pruebas pasa conectada como ese usuario.

**Acceptance Scenarios**:

1. **Given** una base con mailySoft-DB V19 y R__90, **When** quien opera crea el usuario con el SQL del
   repositorio, **Then** el usuario es miembro solo del rol de grupo, tiene el límite de 12 conexiones y
   los tres topes, y no tiene privilegios directos.
2. **Given** ese usuario, **When** se corren las consultas de verificación del contrato, **Then** el rol de
   grupo tiene exactamente las 25 columnas y ningún privilegio a nivel de tabla.
3. **Given** un checkout de mailySoft-DB sin V19, **When** se corren las pruebas con base real, **Then**
   fallan con un mensaje que dice que falta V19.

---

### User Story 3 - Saber si el servicio se puede desplegar contra el esquema vigente (Priority: P3)

Quien despliega consulta la documentación del servicio y sabe que sus dependencias con mailySoft-DB están
cumplidas: la restricción de despliegue que dejó registrada la feature 001 (faltaban columnas, tablas y el
usuario en mailySoft-DB) está resuelta, y los cambios posteriores de mailySoft-DB (V19 a V24) no cambian
las columnas que lee el servicio.

**Why this priority**: Evita que una nota vieja bloquee un despliegue que ya es posible, o que un cambio de
esquema posterior pase sin revisar. Es documentación, sin cambio de comportamiento.

**Independent Test**: La suite completa pasa contra el `main` vigente de mailySoft-DB, y el modelo de
datos de esta feature cita las migraciones revisadas.

**Acceptance Scenarios**:

1. **Given** las tareas de la feature 001, **When** se lee su excepción registrada, **Then** dice que quedó
   resuelta, cuándo y con qué evidencia.
2. **Given** mailySoft-DB en `main` con V24, **When** se corre la suite completa, **Then** pasa.

---

### Edge Cases

- El usuario no es dueño directo pero es miembro de un rol dueño de objetos: hereda los derechos del dueño;
  cuenta como privilegio de más.
- El usuario puede escribir por un rol predefinido de escritura global (por ejemplo, el rol de
  administración del proveedor): cuenta como privilegio de más.
- Un privilegio concedido en la base después de abrir una conexión: la comprobación se hace al abrir cada
  conexión, así que se detecta en la siguiente conexión nueva (reinicio del servicio o conexión perdida),
  no en las que ya están abiertas. La amenaza que se cubre es una configuración equivocada al desplegar.
- La comprobación misma falla (tiempo agotado, conexión perdida): la conexión se descarta como cualquier
  falla de conexión; nunca se usa una conexión sin comprobar.
- Todos los usuarios (`PUBLIC`) pueden crear objetos en el esquema (una base restaurada de una versión
  anterior sin el `REVOKE` de mailySoft-DB R__90): el usuario de solo lectura también podría, así que se
  rechaza hasta que se retire ese permiso.
- El permiso de crear tablas temporales que `PUBLIC` tiene por omisión no cuenta: las transacciones del
  servicio son de solo lectura y no pueden crearlas (contrato de permisos de 001).
- En desarrollo local, conectar con el superusuario de la base local deja de funcionar: hay que crear el
  usuario de solo lectura (quickstart de 001, sección 3).
- La base no responde: el comportamiento es el de hoy (503 por tiempo o conexión); la comprobación no
  agrega esperas cuando no hay conexión.

## Requirements *(mandatory)*

### Functional Requirements

#### Comprobación de privilegios al conectar (historia 1)

- **FR-001**: Al abrir cada conexión nueva con la base compartida, y antes de usarla para cualquier
  consulta del servicio, el servicio MUST comprobar que el usuario con el que se conectó no tiene
  privilegios por encima de los del contrato de solo lectura.
- **FR-002**: Cuenta como privilegio de más cualquiera de estos: (a) ser superusuario; (b) poder crear
  roles o bases de datos, iniciar replicación o saltarse la seguridad por filas; (c) ser dueño, directamente
  o por pertenencia a un rol, de cualquier objeto del esquema de la base compartida; (d) poder insertar,
  modificar, borrar o vaciar cualquier tabla de ese esquema, por concesión directa, por un rol del que es
  miembro o por un rol predefinido de escritura global; (e) poder crear objetos en ese esquema.
- **FR-003**: Si la comprobación encuentra algún privilegio de más, el servicio MUST cerrar esa conexión
  sin usarla y tratarla como base de datos no disponible: el catálogo responde 503 `service_unavailable`
  (catálogo de errores de la feature 001) y la verificación de disponibilidad responde 503 con el chequeo
  `database` en error `connection_error` (contrato de salud v1). No se agregan rutas, campos ni códigos.
- **FR-004**: Cada rechazo MUST dejar en el registro un evento de nivel error que nombre los privilegios
  que sobran, sin el usuario, la contraseña, el host ni la cadena de conexión.
- **FR-005**: Si la comprobación misma no termina (tiempo agotado, conexión perdida u otra falla), la
  conexión MUST descartarse y tratarse como base de datos no disponible, igual que en FR-003. Una conexión
  sin comprobar MUST NOT usarse.
- **FR-006**: Con un usuario que cumple el contrato, las respuestas del catálogo y de salud MUST ser las
  mismas que antes de esta feature. La comprobación MUST hacerse solo al abrir una conexión, no en cada
  petición.
- **FR-007**: La comprobación MUST NOT poder desactivarse por configuración.
- **FR-008**: La comprobación MUST usar solo consultas de lectura sobre la información del sistema que
  cualquier usuario puede leer, sin pedir a mailySoft-DB privilegios nuevos para el usuario de solo
  lectura.

#### Modelo de acceso de mailySoft-DB V19 (historia 2, ya entregada)

- **FR-009**: El servicio MUST conectarse con un usuario propio por ambiente, miembro solo del rol de grupo
  de solo lectura que crea mailySoft-DB V19, con el límite de 12 conexiones y los topes de solo lectura y de
  tiempo en el propio usuario. Los privilegios (las 25 columnas del catálogo) los define solo mailySoft-DB;
  este repositorio no concede ninguno. (Contrato de permisos de la feature 001, actualizado en el PR #1.)
- **FR-010**: Las pruebas con base real MUST aplicar los permisos que despliega mailySoft-DB, conectarse
  como el usuario de solo lectura y comprobar la lista exacta de columnas, la membresía única y la ausencia
  de privilegios directos.

#### Dependencias al día (historia 3)

- **FR-011**: La restricción de despliegue registrada en las tareas de la feature 001 MUST marcarse como
  resuelta, con fecha y evidencia.
- **FR-012**: El modelo de datos de esta feature MUST indicar qué migraciones de mailySoft-DB posteriores a
  la feature 001 se revisaron y que no cambian las columnas que lee el servicio.

### Key Entities *(include if feature involves data)*

- **Usuario de conexión del servicio**: el usuario con el que el servicio abre sus conexiones (uno por
  ambiente). Debe ser miembro solo del rol de grupo de solo lectura y no tener nada propio.
- **Rol de grupo de solo lectura**: provisto por mailySoft-DB; tiene la lectura de las 25 columnas del
  catálogo y nada más.
- **Resultado de la comprobación**: para una conexión recién abierta, la lista de privilegios de más
  encontrados (vacía si el usuario cumple el contrato).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: El 100 % de las peticiones al catálogo atendidas con un usuario con privilegios de más
  (superusuario, dueño de objetos o con permiso de escritura) responden 503, sin que se ejecute ninguna
  consulta del catálogo con esa conexión.
- **SC-002**: Con el usuario correcto, el 100 % de las pruebas existentes del catálogo, de salud y de
  permisos siguen pasando sin cambios en las respuestas esperadas.
- **SC-003**: En el 100 % de los rechazos, el registro contiene un único evento de error que nombra al
  menos uno de los privilegios de FR-002, y ninguno contiene credenciales.
- **SC-004**: Las peticiones atendidas con conexiones ya abiertas no hacen ninguna comprobación adicional:
  el costo se limita a una consulta por conexión nueva.
- **SC-005**: La suite completa pasa contra el `main` vigente de mailySoft-DB.

## Assumptions

- Sin descripción propia de la feature y sin poder preguntar, se eligió la opción recomendada: continuar la
  remediación en curso con lo que le falta a este servicio. Quedan fuera los demás servicios, los cambios
  en mailySoft-DB, la rotación de la contraseña del usuario de migraciones y cualquier cambio en Azure.
- La amenaza principal es una configuración equivocada al desplegar (credenciales de otro usuario en la
  cadena de conexión). Un privilegio concedido mientras el servicio corre se detecta en la siguiente
  conexión nueva.
- El contrato común de salud (de maily-system-api) no cambia: un usuario rechazado se reporta como
  `connection_error`, el código que ya significa que no se obtuvo una conexión utilizable.
- El usuario `maily_public_api` de Azure dev cumple el contrato (solo lectura por columnas heredada del rol
  de grupo; `PUBLIC` sin permiso de crear en el esquema desde R__90), así que esta feature no cambia nada en
  ese ambiente.
- Rechazar el servicio completo (503) ante un usuario con privilegios de más es preferible a seguir
  sirviendo: el catálogo deja de verse, pero no queda una puerta pública con privilegios de dueño.
