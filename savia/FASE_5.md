# Fase 5 — Calidad, pruebas y entrega profesional

## Controles de calidad

- requirements.lock fija las dependencias del servidor; requirements-dev.txt contiene Ruff y pip-audit con versiones fijadas para revisión de calidad. El flujo también fija Playwright para la prueba de navegador. La auditoría del 20 de diciembre de 2026 detectó siete avisos sobre cryptography 46.0.7. Se actualizó a 50.0.0, se repitió la auditoría y no se encontraron vulnerabilidades conocidas en el inventario de esa fecha. pip check también pasó.
- Ruff comprueba errores sintácticos y referencias incompatibles y verifica el formato Python. Node verifica JavaScript. check_workspace.py busca archivos privados y patrones de secretos en el proyecto.
- El flujo .github/workflows/savia.yml ejecuta calidad e integraciones con SQL Server, controlador ODBC y ClamAV. Las pruebas crean bases y cuentas ficticias y eliminan las bases de prueba al terminar.
- La ejecución local con SQL Server Express y Microsoft Defender pasó las regresiones de fases 2, 3, 4 y 6–7.

## Matriz de evidencia para revisión de ASVS

| Área de revisión | Evidencia local | Estado |
| --- | --- | --- |
| Autenticación y recuperación | verify_phase2.py: contraseña, TOTP, código de respaldo, replay, reset, reautenticación | Probado |
| Sesiones y acceso por objeto | verify_phase2.py, verify_phase3.py, verify_phase67.py: roles, IDOR, sesión, CSRF, revocación | Probado |
| Archivos y validación | verify_phase3.py: PDF activo/cifrado, escaneo, tamaño, cuota, concurrencia, integridad y MIME | Probado |
| Registro y respuesta | verify_phase4.py: alertas, métricas agregadas, protección de auditoría y retención | Probado |
| Protección de datos académicos | verify_phase67.py: asignaciones de curso, mensajes privados, calificación de evaluación, asistencia, importación y exportación | Probado |
| Configuración de producción y pruebas independientes | TLS real, SMTP institucional, identidad SQL de privilegios mínimos, pentest autorizado | Pendiente de ambiente institucional |

La matriz identifica áreas y evidencia concreta para la evaluación. La certificación ASVS y una prueba independiente de penetración requieren alcance, ambiente y revisión formal. Los resultados de CI remota también deberán revisarse cuando el repositorio ejecute el flujo.

## Comandos reproducibles

Desde savia, con Python y los entornos configurados:

```text
python -m pip install -r requirements.lock
python -m pip install -r requirements-dev.txt
ruff check --select E9,F63,F7,F82 .
ruff format --check .
node --check verify_browser.cjs
python check_workspace.py
pip-audit -r requirements.lock --disable-pip --no-deps
python -m pip check
python verify_phase2.py
python verify_phase3.py
python verify_phase4.py
python verify_phase67.py
python verify_restore.py
```

Las pruebas integradas necesitan SAVIA_TEST_SQL_CONNECTION con permisos para crear y eliminar bases ficticias. La prueba de navegador utiliza SAVIA_PLAYWRIGHT_MODULE y opcionalmente SAVIA_BROWSER_EXECUTABLE.
