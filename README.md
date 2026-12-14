# Voting API

API REST de votaciones construida con Django REST Framework y PostgreSQL para la prueba técnica de New Inntech S.A.S.

## Tecnologías

- Python 3.14
- Django 5.2 LTS
- Django REST Framework
- PostgreSQL 17+
- psycopg 3

Las versiones instaladas por `requirements.txt` están fijadas para que el entorno sea reproducible.

## Requisitos previos

- Windows y PowerShell.
- Python 3.14.8 o superior dentro de la serie 3.14. La versión usada durante el desarrollo fue 3.14.11.
- PostgreSQL 17 o superior, iniciado como servicio local.
- pgAdmin 4 (incluido con el instalador de PostgreSQL) para crear el rol y las bases de datos.

Comprueba el servicio y la disponibilidad de PostgreSQL desde PowerShell:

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

1. Crea el rol `voting_app`, habilita **Can login** y define una contraseña local. No necesita permisos de superusuario ni de creación de roles.
2. Crea la base `voting_api` y asígnale como propietario `voting_app`.
3. Crea también la base vacía `test_voting_api` con propietario `voting_app`. Se usa exclusivamente para las pruebas automatizadas.

No es necesario instalar Docker ni otro motor de base de datos.

Copia `.env.example` a `.env` (no sobrescribas un `.env` que ya exista) y configura sus valores:

```powershell
Copy-Item .env.example .env
code .env
```

Genera un `SECRET_KEY` local con:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(50))"
```

Guarda el resultado en `SECRET_KEY` y configura `DB_PASSWORD` con la contraseña del rol `voting_app`. No publiques ni compartas el archivo `.env`; está excluido de Git. Para contraseñas que incluyan espacios o `#`, usa comillas dobles en el valor.

Las variables disponibles son:

| Variable | Descripción |
| --- | --- |
| `SECRET_KEY` | Secreto de Django, único para el entorno |
| `DEBUG` | Modo de desarrollo (`True` o `False`) |
| `ALLOWED_HOSTS` | Hosts permitidos separados por comas |
| `DB_NAME` | Nombre de la base principal |
| `DB_USER` | Rol de PostgreSQL |
| `DB_PASSWORD` | Contraseña local del rol |
| `DB_HOST` | Host de PostgreSQL |
| `DB_PORT` | Puerto de PostgreSQL |

Aplica las migraciones y ejecuta el servidor:

```powershell
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

La API estará disponible en `http://127.0.0.1:8000`.

## Endpoints

Las rutas no llevan barra diagonal final. Las solicitudes a las rutas documentadas se deben enviar exactamente como aparecen.

| Método | Ruta | Descripción |
| --- | --- | --- |
| `POST` | `/voters` | Registrar un votante |
| `GET` | `/voters` | Listar votantes |
| `GET` | `/voters/{id}` | Consultar un votante |
| `DELETE` | `/voters/{id}` | Eliminar un votante sin votos |
| `POST` | `/candidates` | Registrar un candidato |
| `GET` | `/candidates` | Listar candidatos |
| `GET` | `/candidates/{id}` | Consultar un candidato |
| `DELETE` | `/candidates/{id}` | Eliminar un candidato sin votos |
| `POST` | `/votes` | Emitir un voto |
| `GET` | `/votes` | Listar votos |
| `GET` | `/votes/statistics` | Consultar totales de votos y votantes que votaron, y resultados por candidato |

### Registrar un votante

Solicitud:

```json
{
  "name": "María López",
  "email": "maria@example.com"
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

`has_voted` lo controla el servidor; el valor enviado por el cliente se ignora.

### Registrar un candidato

Solicitud:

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

El email es obligatorio como ampliación del modelo original: identifica a la persona y permite evitar que sea registrada simultáneamente como votante y candidata. `votes` es de solo lectura para el cliente.

### Emitir un voto

Solicitud:

```json
{
  "voter_id": 1,
  "candidate_id": 1
}
```

Respuesta `201 Created`:

```json
{
  "id": 1,
  "voter_id": 1,
  "candidate_id": 1,
  "created_at": "2026-12-14T18:00:00Z"
}
```

### Estadísticas

`total_votes` representa los votos registrados y `total_voters_voted` cuenta los `voter_id` distintos presentes en `Vote`; este último no se deriva de `has_voted`. El porcentaje se calcula por candidato con dos decimales. Por ejemplo, si hay tres votos emitidos por tres votantes:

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

Si no hay registros en `Vote`, ambos totales son `0`. Si tampoco hay candidatos, `candidates` es una lista vacía. Esta captura muestra esa respuesta real del endpoint:

![Respuesta del endpoint de estadísticas](statistics.png)

## Ejemplos con curl en PowerShell

Usa `curl.exe` (no el alias `curl` de PowerShell). Sustituye los identificadores por los valores recibidos en las respuestas:

```powershell
curl.exe -X POST http://127.0.0.1:8000/voters `
  -H "Content-Type: application/json" `
  --data-raw '{"name":"María López","email":"maria@example.com"}'

curl.exe -X POST http://127.0.0.1:8000/candidates `
  -H "Content-Type: application/json" `
  --data-raw '{"name":"Ana Pérez","email":"ana@example.com","party":"Verde"}'

curl.exe -X POST http://127.0.0.1:8000/votes `
  -H "Content-Type: application/json" `
  --data-raw '{"voter_id":1,"candidate_id":1}'

curl.exe http://127.0.0.1:8000/votes/statistics
```

También se pueden importar estas solicitudes en Postman o Insomnia usando `Content-Type: application/json`.

## Validaciones y errores

- `400 Bad Request`: campos obligatorios ausentes o email inválido.
- `404 Not Found`: votante o candidato inexistente.
- `409 Conflict`: email ya registrado, votante que intenta votar de nuevo o eliminación de una entidad que tiene votos.
- `204 No Content`: eliminación exitosa.

Ejemplo de email duplicado:

```json
{
  "email": "This email is already registered."
}
```

La API de la prueba no implementa autenticación. No debe exponerse públicamente sin añadir autenticación, permisos y configuración de despliegue apropiados.

## Reglas de integridad

- `PersonIdentity` es la tabla interna de identidad. Su restricción única de base de datos sobre `lower(email)` hace que el email sea único sin distinguir mayúsculas y minúsculas.
- Cada alta crea una identidad con un rol (`voter` o `candidate`) y su registro asociado dentro de una transacción. Los endpoints no permiten enlazar identidades existentes; la restricción única de email en PostgreSQL impide registrar otra identidad para la misma dirección.
- La base de datos impone que un votante aparezca como máximo una vez en Vote mediante una restricción `UNIQUE`.
- El servicio de votación bloquea las filas con `select_for_update()` y ejecuta la creación del voto, la actualización de `has_voted` y el incremento del contador en una transacción atómica.
- El contador del candidato se incrementa con una operación `F()` de base de datos; el serializer no permite que el cliente lo modifique.
- Las estadísticas cuentan registros Vote y devuelven `0` por candidato si aún no existen votos.
- `PROTECT` impide borrar votantes o candidatos relacionados con votos. La API responde `409` en ese caso.

## Pruebas automatizadas

Las pruebas usan PostgreSQL, no SQLite. La base `test_voting_api` debe existir y pertenecer a `voting_app`. Se usa `--keepdb` para reutilizar esa base aislada sin conceder al usuario de aplicación permisos para crear bases ni tocar `voting_api`.

```powershell
.\.venv\Scripts\python.exe manage.py test voting --keepdb
```

Las pruebas cubren registros, emails duplicados (incluida la restricción directa de PostgreSQL), conflictos de rol, emisión y duplicación de votos, candidatos y votantes inexistentes, actualización de campos, estadísticas con y sin votos, el conteo de votantes desde IDs distintos en `Vote` independientemente de `has_voted`, restricciones de eliminación e integridad transaccional.

## Git y secretos

`.gitignore` excluye `.venv/`, `__pycache__/`, `.env`, archivos temporales, bases SQLite y configuración personal de VS Code. El archivo `.env.example` contiene solo valores de ejemplo; nunca agregues contraseñas ni tokens al repositorio.
