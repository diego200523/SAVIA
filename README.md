# SAVIA LMS

Plataforma de aprendizaje adaptable a computadoras y teléfonos con perfiles de estudiantes, docentes, administradores y superadministradores.

## Instalación

1. Instala Python 3.13, SQL Server y Microsoft ODBC Driver 18.
2. Crea una base de datos vacía para SAVIA.
3. Sigue la [guía de instalación](savia/README.md) para configurar la conexión, preparar la base y arrancar el servidor.

La estructura de la base está en `savia/schema.sql` y `savia/migrations/`. El contenido académico ficticio está disponible en `savia/demo_academico.json`. Cada instalación debe configurar su conexión y clave MFA.
