# Estado del entorno e inventario (fases 0 y 1)

## Entorno local

SAVIA utiliza navegador, HTML/CSS/JavaScript, Flask y Waitress, con SQL Server Express y ODBC 18. El servicio escucha en 127.0.0.1:4000 y la base local se llama SaviaLmsPython. El PDF de entregas se almacena como binario privado en SQL Server. Microsoft Defender realiza inspección antimalware en el equipo.

```mermaid
flowchart LR
  Usuario[Navegador] -->|HTTP local| App[Waitress / Flask]
  App -->|ODBC cifrado local| SQL[(SQL Server)]
  App --> Scanner[Inspector PDF y Defender]
  SQL --> BAK[Respaldos locales]
  App -. Correo institucional futuro .-> SMTP[SMTP]
```

## Inventario y clasificación

| Datos | Finalidad | Sensibilidad |
| --- | --- | --- |
| Directorio de cuentas y correos | Identidad y acceso institucional | Personal |
| Hashes, secretos MFA cifrados, tokens y sesiones | Protección de cuentas | Restringida |
| Matrículas, progreso, entregas y calificaciones | Gestión académica | Restringida |
| Mensajes, foros, soporte y tutorías | Acompañamiento y comunicación académica | Restringida |
| Materiales de curso | Enseñanza | Académica con acceso por curso |
| Bitácora, alertas y métricas | Respuesta a incidentes y operación | Restringida |

Los datos del entorno real local y las cuentas ficticias de pruebas se mantienen en bases distintas. Las migraciones son aditivas y registran SHA-256; las pruebas de integración verifican objetos y permisos en bases temporales. El repositorio tiene control de archivos privados y secretos.

## Estado de controles

- Configuración de conexión y clave MFA en variables de ambiente; la clave local se encuentra fuera del proyecto. Las cuentas administrativas requieren MFA.
- Cookies de sesión HttpOnly, protección CSRF, CSP y demás cabeceras en la aplicación. Para publicación debe existir HTTPS real, certificado válido y cookies Secure.
- Limitadores de autenticación y operaciones persistidos en SQL Server; pruebas de recuperación y bloqueo documentadas en las fases 2 y 3.
- Respaldo local previo a las migraciones de fases 4 a 7 con COPY_ONLY, CHECKSUM y RESTORE VERIFYONLY. Se realizó además un ensayo de restauración con DBCC CHECKDB tanto en datos ficticios como en una copia temporal del respaldo real. La política institucional de cifrado de respaldos, custodia y retención debe ser definida antes de producción.

## Responsables y riesgos por cerrar

El equipo institucional deberá asignar responsables de operación, desarrollo, seguridad y privacidad. Se mantiene como trabajo pendiente la publicación HTTPS con dominio aprobado, la configuración de proveedor de correo institucional, una identidad de SQL Server con privilegios mínimos, monitor externo, cifrado de respaldos conforme a política, restauración periódica y revisión independiente. El entorno actual permanece local.

Los flujos de usuario, la evaluación de privacidad y la priorización de mejoras se documentan en FASE_2.md a FASE_7.md.
