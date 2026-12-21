# Fase 4 — observabilidad y respuesta a incidentes

- La bitácora de SQL Server conserva eventos de identidad, roles, matrículas, notas, archivos y solicitudes administrativas. Un trigger impide actualización o eliminación ordinaria de la bitácora. La cuenta propietaria de la base conserva facultades de mantenimiento; en producción debe usarse una identidad de servicio con permisos mínimos y una cuenta de auditoría independiente.
- Las métricas API se agrupan por minuto, ruta registrada, método, estado y latencia. No contienen cuerpos, cookies, claves MFA, tokens ni consultas de usuario. La consola Seguridad presenta solicitudes de 24 horas, respuestas sin error de servidor, latencia, tamaño de la base, almacenamiento y edad del último respaldo.
- Las alertas se generan por fallos repetidos de autenticación, accesos administrativos rechazados, cambios de privilegios, errores de API, inspecciones de PDF y latencia elevada. El superadministrador puede revisar o resolver una alerta previo control de identidad. El correo de alertas críticas se envía al contacto configurado en SAVIA_SECURITY_ALERT_EMAIL únicamente cuando existe SMTP operativo.
- La limpieza operativa mediante maintenance.py conserva 30 días de métricas y elimina limitadores y desafíos ya caducados. La conservación o eliminación de la bitácora requiere aprobación de la política institucional; no se eliminan registros académicos automáticamente.
- Los eventos pueden consultarse con búsqueda y paginación en Seguridad. La revisión y resolución de alertas se auditan. La disponibilidad medida se refiere a respuestas observadas por la aplicación; para indisponibilidad total deberá existir un monitor externo.

## Respuesta a incidentes

| Incidente | Contención inmediata | Recuperación y evidencia |
| --- | --- | --- |
| Cuenta comprometida | Revisar MFA, suspender cuenta según autorización y revocar sesiones | Verificar identidad, cambiar contraseña, sustituir el autenticador y guardar bitácora |
| Fuga de datos | Limitar accesos, preservar evidencias, avisar al responsable de seguridad y privacidad | Determinar alcance, afectados, obligaciones de notificación y remediación |
| PDF sospechoso | Bloquear descarga, conservar los bytes para investigación aislada | Revisar con antimalware actualizado y solicitar una entrega limpia |
| Servicio indisponible | Consultar estado de SQL Server, logs y métricas; detener cambios concurrentes | Restaurar primero en base separada, verificar integridad y planificar reactivación |
| Daño o pérdida de base | Proteger respaldos y detener escrituras | Restaurar copia verificada, comprobar notas y adjuntos, registrar tiempos y decisión |

Responsables propuestos: administrador de infraestructura, superadministrador de SAVIA y responsable institucional de privacidad. Antes de producción deben quedar asignados contactos, horarios y escalamiento.

## Evidencia

verify_phase4.py comprueba alertas, registros agregados, autorización, resolución, historial, retención e inmutabilidad de la bitácora en una base ficticia. verify_restore.py realizó respaldo con CHECKSUM, VERIFYONLY, restauración y DBCC CHECKDB sobre registros ficticios. Se verificó el marcador restaurado y se limpiaron las bases y el archivo de ensayo. Antes de desplegar las migraciones 004–007 se creó un respaldo COPY_ONLY con CHECKSUM de la base real SaviaLmsPython, se validó con RESTORE VERIFYONLY y se mantuvo en el directorio de respaldos de SQL Server. La comprobación de migración confirmó los mismos registros académicos y el mismo hash del PDF existente. Después del despliegue, se restauró ese respaldo real en una base SQL Server temporal con CHECKSUM, se ejecutó DBCC CHECKDB y se compararon nueve tablas y el hash del PDF contra la base activa. La restauración y verificación tomó aproximadamente 0,58 segundos en este equipo; se eliminó solo la copia temporal de ensayo, conservando el respaldo local verificado.

La entrega de correo, un monitor independiente y el ejercicio institucional formal quedan pendientes de la configuración de producción. Referencias: [OWASP Logging](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html), [Microsoft SQL Server RESTORE VERIFYONLY](https://learn.microsoft.com/en-us/sql/t-sql/statements/restore-statements-verifyonly-transact-sql).
