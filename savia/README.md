# SAVIA LMS

SAVIA es un aula virtual con Python y Flask en el servidor, JavaScript nativo en el navegador, HTML y CSS para la interfaz, y Microsoft SQL Server para los datos. La aplicación no necesita compilar el frontend.

## Ejecutar en Windows

En PowerShell, abre la carpeta `savia`. Usa Python 3.12 o posterior y el controlador Microsoft ODBC 18 para SQL Server.

```powershell
py -3.13 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.lock
$env:SAVIA_SQL_CONNECTION = 'Driver={ODBC Driver 18 for SQL Server};Server=.\SQLEXPRESS;Database=SaviaLmsPython;Trusted_Connection=yes;Encrypt=yes;TrustServerCertificate=yes'
$env:SAVIA_INSECURE_LOCAL = '1'
$claveMfa = Join-Path $env:LOCALAPPDATA 'SAVIA/mfa.key'
if (-not (Test-Path -LiteralPath $claveMfa)) {
    New-Item -ItemType Directory -Force -Path (Split-Path $claveMfa) | Out-Null
    & .\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())" | Set-Content -LiteralPath $claveMfa -Encoding ascii
}
$env:SAVIA_MFA_KEY = (Get-Content -LiteralPath $claveMfa -Raw).Trim()
```

Si la base está vacía, crea sus tablas y la primera cuenta de superadministrador con el siguiente comando. El inicializador solicitará una contraseña.

```powershell
& .\.venv\Scripts\python.exe setup_db.py --admin 'admin@ejemplo.edu.ec'
```

Para iniciar SAVIA:

```powershell
& .\.venv\Scripts\python.exe migrate.py
& .\.venv\Scripts\waitress-serve.exe --listen=127.0.0.1:4000 --max-request-body-size=6291456 --max-request-header-size=16384 --channel-timeout=60 app:app
```

Abre [SAVIA en tu navegador](http://127.0.0.1:4000). La conexión del ejemplo usa la autenticación de Windows y la instancia local SQLEXPRESS. `TrustServerCertificate=yes` y `SAVIA_INSECURE_LOCAL=1` son valores para este entorno local. Para un despliegue HTTPS, deja `SAVIA_INSECURE_LOCAL` sin definir y configura SQL Server con un certificado válido y `TrustServerCertificate=no`. Las credenciales de conexión van en variables de entorno.

El estado del entorno y los riesgos de infraestructura se encuentran en [Inventario y despliegue (fases 0 y 1)](FASE_0_1.md).

Para actualizar una base existente y configurar MFA y recuperación de acceso, sigue [Fase 2 — identidad, autorización y privacidad](FASE_2.md). Ejecuta `python migrate.py` antes de iniciar la versión nueva. Las cuentas administrativas requieren la variable `SAVIA_MFA_KEY` y registran su aplicación de autenticación en el siguiente acceso.

El procedimiento de inspección de archivos y protección de la API se documenta en [Fase 3 — archivos, API e integridad de datos](FASE_3.md). Después de migrar una base existente, ejecuta review_existing_pdfs.py para revisar los adjuntos anteriores.

Las fases siguientes amplían las funciones de la plataforma. Consulta los informes de [observabilidad y respuesta](FASE_4.md), [calidad y pruebas](FASE_5.md), [accesibilidad](FASE_6.md) y [servicios académicos](FASE_7.md). Ejecuta `migrate.py` para aplicar las migraciones pendientes. La limpieza de métricas y registros temporales se ejecuta con `maintenance.py` bajo la cuenta de servicio.

## Preparar otra base de datos

En SQL Server crea una base de datos vacía y exclusiva para SAVIA. Ajusta `SAVIA_SQL_CONNECTION` para apuntar a ella. El inicializador rechaza bases que ya contienen tablas.

Para migrar un respaldo del proyecto anterior:

```powershell
& .\.venv\Scripts\python.exe setup_db.py --zip 'C:\ruta\savia-lms.zip'
```

Para iniciar desde cero:

```powershell
& .\.venv\Scripts\python.exe setup_db.py --admin 'admin@ejemplo.edu.ec'
```

La importación lee SQLite únicamente desde una copia temporal del ZIP, con el archivo WAL cuando está disponible. Conserva identificadores, hashes de contraseña, relaciones, historial académico, bitácora y PDF adjuntos. Los PDF quedan en SQL Server y se entregan como descarga con autorización. Las sesiones antiguas quedan fuera de la importación. Cada persona debe iniciar sesión de nuevo. Revisa y cambia las contraseñas de demostración antes de publicar la plataforma.

## Dónde editar

| Archivo | Contenido |
| --- | --- |
| `app.py` | Rutas, sesiones, permisos y reglas académicas |
| `schema.sql` | Tablas, relaciones e índices de SQL Server |
| `setup_db.py` | Inicialización e importación del respaldo |
| `templates/index.html` | Estructura de la interfaz |
| `static/savia.js` | Navegación, formularios y llamadas a la API |
| `static/savia.css` | Colores, tipografía y diseño adaptable |

[Guía de conexión y cifrado de ODBC de Microsoft](https://learn.microsoft.com/en-us/sql/connect/python/mssql-django/connection-options?view=sql-server-ver17)

## Datos académicos de demostración

`demo_academico.json` contiene las lecturas, actividades y preguntas específicas de diez asignaturas. `seed_demo_academico.py` crea estudiantes y docentes ficticios, cursos, matrículas y ejemplos de uso de los servicios académicos con una transacción y un registro de carga que impide duplicados. Las contraseñas se generan aleatoriamente y los hashes se almacenan en SQL Server.

Desde savia, con la conexión SQL configurada, usa `python seed_demo_academico.py` para una vista previa. `python seed_demo_academico.py --apply --database SaviaLmsPython` aplica la carga de demostración una sola vez. Para otro ambiente especifica su nombre de base y comprueba que las tres asignaturas iniciales estén presentes. Antes de una carga real conviene conservar un respaldo verificado.
