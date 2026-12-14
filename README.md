# Voting API

API REST de votaciones para la prueba técnica de New Inntech S.A.S. Está
construida con Django REST Framework y PostgreSQL e incluye autenticación JWT,
permisos por rol y paginación.

## Tecnologías

- Python 3.14
- Django 5.2 LTS
- Django REST Framework
- djangorestframework-simplejwt
- PostgreSQL 17+
- psycopg 3

Las versiones instaladas por `requirements.txt` están fijadas para que el
entorno sea reproducible.

## Requisitos previos

- Windows y PowerShell.
- Python 3.14.8 o superior dentro de la serie 3.14. La versión usada durante el
  desarrollo fue 3.14.11.
- PostgreSQL 17 o superior, iniciado como servicio local.
- pgAdmin 4 (incluido con el instalador de PostgreSQL) para crear el rol y las
  bases de datos.

Los siguientes comandos de comprobación corresponden a PostgreSQL 17: usan el
servicio `postgresql-x64-17` y la ruta de instalación de esa versión. El nombre
del servicio y la ruta del ejecutable pueden variar según la versión instalada;
ajústalos si utilizas otra versión.

```powershell
Get-Service postgresql-x64-17
& 'C:\Program Files\PostgreSQL\17\bin\pg_isready.exe' -h 127.0.0.1 -p 5432
```

Si el servicio está detenido, inicia PowerShell como administrador y ejecuta:

```powershell
Start-Service postgresql-x64-17
```

## Instalación y configuración local

Desde la carpeta del proyecto:

```powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

En pgAdmin, conectado al PostgreSQL local:

1. Crea el rol `voting_app`, habilita **Can login** y define una contraseña
   local. No necesita permisos de superusuario ni de creación de roles.
2. Crea la base `voting_api` y asígnale como propietario `voting_app`.
3. Crea también la base `test_voting_api` con propietario `voting_app`. Se usa
   exclusivamente para las pruebas automatizadas.

No es necesario instalar Docker ni otro motor de base de datos.

Si `.env` no existe, el siguiente bloque lo copia desde `.env.example`. Si ya
existe, lo conserva sin modificarlo. Después abre el archivo para editar su
configuración:

```powershell
if (-not (Test-Path .env)) {
    Copy-Item .env.example .env
    Write-Output ".env creado desde .env.example."
}
else {
    Write-Output ".env ya existe; se conservó sin cambios."
}
code .env
```

Genera un `SECRET_KEY` local con:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(50))"
```

Guarda el resultado en `SECRET_KEY` y configura `DB_PASSWORD` con la contraseña
del rol `voting_app`. No publiques ni compartas el archivo `.env`; está
excluido de Git. Para contraseñas que incluyan espacios o `#`, usa comillas
dobles en el valor.

| Variable | Descripción |
| --- | --- |
| `SECRET_KEY` | Secreto de Django y firma JWT, único para el entorno |
| `DEBUG` | Modo de desarrollo (`True` o `False`) |
| `ALLOWED_HOSTS` | Hosts permitidos separados por comas |
| `DB_NAME` | Nombre de la base principal |
| `DB_USER` | Rol de PostgreSQL |
| `DB_PASSWORD` | Contraseña local del rol |
| `DB_HOST` | Host de PostgreSQL |
| `DB_PORT` | Puerto de PostgreSQL |
| `TEST_DB_NAME` | Opcional: nombre de una base de pruebas alternativa ya creada |

Aplica las migraciones, crea el usuario administrador y ejecuta el servidor:

```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

La API estará disponible en `http://127.0.0.1:8000`. El correo configurado en
`createsuperuser` se utiliza para obtener un JWT de administrador.

El proyecto no implementa una página de inicio en `/`. Por eso,
`http://127.0.0.1:8000/` devuelve un `404` esperado y no indica que el servidor
esté fallando. Para probar la API, utiliza las rutas documentadas, por ejemplo
`/candidates`, `/votes/statistics` o `/auth/register`.

## Autenticación y permisos

El registro público crea una cuenta normal y su perfil de votante dentro de
una transacción. Los candidatos no se pueden registrar mediante el endpoint
público. Las operaciones administrativas requieren una cuenta Django con
`is_staff=True`; los votantes solo pueden emitir su propio voto y consultar
su perfil.

1. Registra un votante con `POST /auth/register`.
2. Obtén los tokens con `POST /auth/token`, usando correo y contraseña.
3. Envía el token de acceso en las rutas protegidas:

```http
Authorization: Bearer <access_token>
```

El token de acceso vence en 15 minutos y el token de renovación en un día. Usa
`POST /auth/token/refresh` con el token `refresh` para obtener un nuevo token de
acceso.

## Endpoints

Las rutas no llevan barra diagonal final. Las solicitudes se deben enviar
exactamente como aparecen.

| Método | Ruta | Acceso | Descripción |
| --- | --- | --- | --- |
| `POST` | `/auth/register` | Público | Registrar cuenta y perfil de votante |
| `POST` | `/auth/token` | Público | Obtener tokens JWT con email y contraseña |
| `POST` | `/auth/token/refresh` | Público | Renovar el token de acceso |
| `GET` | `/voters` | Administrador | Listar votantes |
| `POST` | `/voters` | Administrador | Registrar un votante manualmente |
| `GET` | `/voters/{id}` | Administrador | Consultar un votante |
| `DELETE` | `/voters/{id}` | Administrador | Eliminar un votante sin votos |
| `GET` | `/voters/me` | Votante autenticado | Consultar el propio perfil |
| `GET` | `/candidates` | Público | Listar candidatos |
| `POST` | `/candidates` | Administrador | Registrar un candidato |
| `GET` | `/candidates/{id}` | Público | Consultar un candidato |
| `DELETE` | `/candidates/{id}` | Administrador | Eliminar un candidato sin votos |
| `POST` | `/votes` | Votante autenticado | Emitir el voto propio |
| `GET` | `/votes` | Administrador | Listar votos |
| `GET` | `/votes/statistics` | Público | Consultar totales, porcentajes y resultados |

### Registrar un votante y obtener un token

Solicitud a `POST /auth/register`:

```json
{
  "name": "María López",
  "email": "maria@example.com",
  "password": "Cambiar-Esta-Contraseña-92!"
}
```

Respuesta `201 Created`:

```json
{
  "id": 1,
  "name": "María López",
  "email": "maria@example.com",
  "has_voted": false
}
```

Solicitud a `POST /auth/token`:

```json
{
  "email": "maria@example.com",
  "password": "Cambiar-Esta-Contraseña-92!"
}
```

La respuesta contiene `access` y `refresh`. Nunca almacenes contraseñas en
texto plano.

`POST /voters` también permite que un administrador cree votantes sin una
cuenta de acceso. `has_voted` lo controla el servidor; el valor enviado por el
cliente se ignora.

### Registrar un candidato

Solicitud a `POST /candidates` (requiere el JWT de un administrador):

```json
{
  "name": "Ana Pérez",
  "email": "ana@example.com",
  "party": "Partido Verde"
}
```

Respuesta `201 Created`:

```json
{
  "id": 1,
  "name": "Ana Pérez",
  "email": "ana@example.com",
  "party": "Partido Verde",
  "votes": 0
}
```

El email es obligatorio como ampliación del modelo original para identificar a
la persona. El correo debe ser único y no puede estar asociado previamente a
otro votante o candidato, independientemente de las mayúsculas y minúsculas.
`votes` es de solo lectura para el cliente.

### Emitir un voto

El votante autenticado no envía su propio identificador; la API lo obtiene del
JWT. Solicitud a `POST /votes`:

```json
{
  "candidate_id": 1
}
```

El valor `1` es ilustrativo; en una solicitud real utiliza el `id` devuelto al
crear el candidato.

Respuesta `201 Created`:

```json
{
  "id": 1,
  "voter_id": 1,
  "candidate_id": 1,
  "created_at": "2026-12-14T18:00:00Z"
}
```

### Paginación

Las listas de votantes, candidatos y votos devuelven un objeto con `count`,
`next`, `previous` y `results`. `page` indica el número de página, empezando
por 1; `page_size` indica cuántos elementos se solicitan por página. Si se
omite `page_size`, el tamaño predeterminado es 10; el máximo es 100:

```text
GET /candidates?page=2&page_size=5
```

Con 12 candidatos y ordenados por ID, la página 2 contiene los candidatos del
6 al 10. Ejemplo de respuesta con cinco objetos del formato real de
`CandidateSerializer`:

```json
{
  "count": 12,
  "next": "http://127.0.0.1:8000/candidates?page=3&page_size=5",
  "previous": "http://127.0.0.1:8000/candidates?page=1&page_size=5",
  "results": [
    {
      "id": 6,
      "name": "Candidato 6",
      "email": "candidato6@example.com",
      "party": "Partido A",
      "votes": 0
    },
    {
      "id": 7,
      "name": "Candidato 7",
      "email": "candidato7@example.com",
      "party": "Partido B",
      "votes": 0
    },
    {
      "id": 8,
      "name": "Candidato 8",
      "email": "candidato8@example.com",
      "party": "Partido A",
      "votes": 0
    },
    {
      "id": 9,
      "name": "Candidato 9",
      "email": "candidato9@example.com",
      "party": "Partido B",
      "votes": 0
    },
    {
      "id": 10,
      "name": "Candidato 10",
      "email": "candidato10@example.com",
      "party": "Partido A",
      "votes": 0
    }
  ]
}
```

### Estadísticas

`total_votes` representa los votos registrados y `total_voters_voted` cuenta
los `voter_id` distintos presentes en `Vote`; este último no se deriva de
`has_voted`. El porcentaje se calcula por candidato con dos decimales. Por
ejemplo, si hay tres votos emitidos por tres votantes:

```json
{
  "total_votes": 3,
  "total_voters_voted": 3,
  "candidates": [
    {
      "candidate_id": 1,
      "name": "Ana Pérez",
      "party": "Verde",
      "votes": 2,
      "percentage": 66.67
    },
    {
      "candidate_id": 2,
      "name": "Luis Gómez",
      "party": "Azul",
      "votes": 1,
      "percentage": 33.33
    }
  ]
}
```

Si no hay registros en `Vote`, ambos totales son `0`; si tampoco hay
candidatos, `candidates` es una lista vacía. Esta captura muestra una respuesta
real del endpoint sin votos:

![Respuesta del endpoint de estadísticas](statistics.png)

## Ejemplos con curl en PowerShell

Usa `curl.exe` (no el alias `curl` de PowerShell). Los datos de acceso son
ejemplos: reemplázalos por credenciales de prueba.

```powershell
$voterRegistration = curl.exe -X POST http://127.0.0.1:8000/auth/register `
  -H "Content-Type: application/json" `
  --data-raw '{"name":"María López","email":"maria@example.com","password":"Cambiar-Esta-Contraseña-92!"}' |
  ConvertFrom-Json
$voterRegistration | ConvertTo-Json -Depth 5

$tokens = curl.exe -X POST http://127.0.0.1:8000/auth/token `
  -H "Content-Type: application/json" `
  --data-raw '{"email":"maria@example.com","password":"Cambiar-Esta-Contraseña-92!"}' |
  ConvertFrom-Json
```

Antes de obtener el JWT administrativo, crea la cuenta con
`python manage.py createsuperuser`. Usa el mismo correo y la misma contraseña
configurados para esa cuenta. En el siguiente ejemplo, `admin@example.com` y
`<admin-password>` son marcadores: reemplázalos por las credenciales reales del
administrador.

```powershell
$adminTokens = curl.exe -X POST http://127.0.0.1:8000/auth/token `
  -H "Content-Type: application/json" `
  --data-raw '{"email":"admin@example.com","password":"<admin-password>"}' |
  ConvertFrom-Json

$candidate = curl.exe -X POST http://127.0.0.1:8000/candidates `
  -H "Content-Type: application/json" `
  -H "Authorization: Bearer $($adminTokens.access)" `
  --data-raw '{"name":"Ana Pérez","email":"ana@example.com","party":"Verde"}' |
  ConvertFrom-Json

$votePayload = @{ candidate_id = $candidate.id } | ConvertTo-Json -Compress
curl.exe -X POST http://127.0.0.1:8000/votes `
  -H "Content-Type: application/json" `
  -H "Authorization: Bearer $($tokens.access)" `
  --data-raw $votePayload

curl.exe http://127.0.0.1:8000/voters/me `
  -H "Authorization: Bearer $($tokens.access)"

curl.exe http://127.0.0.1:8000/votes/statistics
```

El voto usa el `id` devuelto en la respuesta de creación del candidato; no se
asume un identificador fijo. El correo del votante de prueba debe ser nuevo y
no estar registrado. Las credenciales administrativas deben pertenecer a la
cuenta creada previamente mediante `python manage.py createsuperuser`. Las
solicitudes se pueden importar también en Postman o Insomnia.

## Validaciones y errores

- `400 Bad Request`: campos ausentes o inválidos, contraseña que no supera las
  validaciones o intento de enviar `voter_id` al emitir un voto.
- `401 Unauthorized`: falta un JWT válido o las credenciales son incorrectas.
- `403 Forbidden`: usuario autenticado sin el rol necesario.
- `404 Not Found`: votante o candidato inexistente.
- `409 Conflict`: email ya registrado, votante que intenta votar de nuevo o
  eliminación de una entidad que tiene votos.
- `204 No Content`: eliminación exitosa.

## Reglas de integridad

- `PersonIdentity` es la tabla interna de identidad. Su restricción única de
  base de datos sobre `lower(email)` hace que el email sea único sin distinguir
  mayúsculas y minúsculas.
- El registro público crea una cuenta Django y un votante vinculado en una
  transacción. Una cuenta solo se asocia a un perfil de votante; los usuarios
  creados por `createsuperuser` conservan sus permisos administrativos.
- La cuenta autenticada determina qué votante emite el voto. El cliente no
  puede elegir o suplantar otro `voter_id`.
- La base de datos impone que un votante aparezca como máximo una vez en `Vote`
  mediante una restricción `UNIQUE`.
- El servicio de votación bloquea las filas con `select_for_update()` y
  ejecuta la creación del voto, la actualización de `has_voted` y el
  incremento del contador en una transacción atómica.
- El contador del candidato se incrementa con una operación `F()` de base de
  datos; el serializer no permite que el cliente lo modifique.
- Las estadísticas cuentan registros `Vote` y devuelven `0` por candidato si
  aún no existen votos.
- `PROTECT` impide borrar votantes o candidatos relacionados con votos. La API
  responde `409` en ese caso.
- Al borrar un votante sin votos, su cuenta vinculada solo se elimina si es una
  cuenta ordinaria; las cuentas con `is_staff` o `is_superuser` se conservan.

## Pruebas automatizadas

Las pruebas usan PostgreSQL, no SQLite. La base configurada para pruebas debe
existir y pertenecer a `voting_app`. El comando usa `--keepdb` para preservar
esa base y no tocar `voting_api`:

```powershell
.\.venv\Scripts\python.exe manage.py test voting --keepdb
```

Si la base de pruebas existente contiene datos, no la restablezcas para ejecutar
esta suite. Crea una base de pruebas nueva desde pgAdmin (por ejemplo,
`test_voting_api_auth`), asígnala a `voting_app` y configura en `.env`:

```text
TEST_DB_NAME=test_voting_api_auth
```

Las pruebas cubren registro, contraseñas, JWT, permisos, paginación, correos
duplicados, emisión y duplicación de votos, candidatos inexistentes,
actualización de `has_voted`, estadísticas, restricciones de eliminación e
integridad transaccional.

## Git y secretos

`.gitignore` excluye `.venv/`, `__pycache__/`, `.env`, archivos temporales,
bases SQLite y configuración personal de VS Code. `.env.example` solo contiene
valores de ejemplo; nunca agregues contraseñas ni tokens al repositorio.
