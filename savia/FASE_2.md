# Fase 2 — identidad, autorización y privacidad

## Controles de identidad

- **MFA:** las cuentas ADMINISTRATIVO y SUPERADMIN deben registrar una aplicación TOTP en el siguiente acceso. Se requiere contraseña y código antes de emitir una sesión. La clave TOTP se cifra con Fernet y una clave independiente de SQL Server. Los diez códigos de respaldo se muestran una sola vez, se almacenan como hashes y se consumen individualmente. El cambio de códigos exige reautenticación.
- **Sesiones:** duración absoluta de 8 horas. Inactividad máxima de 15 minutos para cuentas privilegiadas y 30 minutos para docentes/estudiantes. Máximo de 3 sesiones simultáneas privilegiadas y 5 ordinarias. El exceso revoca las más antiguas. Cambiar contraseña o rol, suspender una cuenta y recuperar una contraseña revoca las sesiones correspondientes. El identificador y CSRF se renuevan al reautenticar y al cambiar contraseña.
- **Operaciones sensibles:** la creación/actualización de cuentas, la administración de cursos y matrículas, las calificaciones, la publicación institucional, la revocación de sesiones y los códigos de respaldo requieren autenticación reciente (5 minutos). La reautenticación verifica contraseña y, si corresponde, un nuevo código TOTP.
- **Correo:** los enlaces de verificación y recuperación incluyen tokens aleatorios de un solo uso que se almacenan como hashes. Caducan a los 30 y 20 minutos, respectivamente. La recuperación exige un correo previamente verificado. Las cuentas con MFA requieren un segundo factor también al recuperar la contraseña. Se registran notificaciones de cambios de cuenta en Perfil y se envían por correo cuando está configurado y verificado.
- **Recuperación de MFA:** un titular puede usar un código de respaldo para entrar y recuperar el acceso. Desde Perfil puede reemplazar su aplicación de autenticación verificando su contraseña y otro código actual o de respaldo. Al confirmar el nuevo autenticador se invalidan las sesiones y los códigos anteriores. Si pierde ambos factores, la institución debe verificar su identidad por un canal independiente y autorizar formalmente una recuperación controlada. No existe un bypass público ni restablecimiento de MFA por correo solo.

Referencias técnicas: [OWASP MFA](https://cheatsheetseries.owasp.org/cheatsheets/Multifactor_Authentication_Cheat_Sheet.html), [OWASP sesiones](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html), [OWASP recuperación](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html).

## Matriz de autorización

| Recurso / acción | Estudiante | Docente | Administrativo | Superadministrador |
| --- | --- | --- | --- | --- |
| Login, recuperación, perfil, contraseña y sesiones | Cuenta propia | Cuenta propia | Cuenta propia + MFA | Cuenta propia + MFA |
| Panel, lista y detalle de cursos | Matriculado | Curso asignado | Todos | Todos |
| Módulos y lecciones: crear | — | Curso asignado | — | — |
| Progreso de lección: marcar/quitar | Propio, curso matriculado | — | — | — |
| Actividades: crear | — | Curso asignado | — | — |
| Entrega: crear/reemplazar | Propia, matriculado y sin calificar | — | — | — |
| PDF de una entrega: leer | Propio, curso matriculado | Curso asignado | Todos | Todos |
| Entregas y notas: leer | Propias | Curso asignado | Todos | Todos |
| Entregas: calificar | — | Curso asignado | — | — |
| Calendario y avisos: leer | Cursos matriculados e institucional | Cursos asignados e institucional | Todos | Todos |
| Avisos: publicar | — | Curso asignado | Cursos e institucional | Cursos e institucional |
| Usuarios: listar | — | — | Directorio | Directorio |
| Usuarios: crear/modificar rol o estado | — | — | Excepto SUPERADMIN | Todos, excepto modificar el propio rol/estado |
| Cursos y matrículas: administrar | — | — | Todos | Todos |
| Seguridad: auditoría, MFA privilegiado, revocar sesiones ajenas | — | — | — | Todas |

Los permisos se validan en el servidor mediante authenticated, scope, course y restricciones específicas por objeto. El progreso, las entregas y las consultas de estudiantes obtienen el identificador desde la sesión. Un rol o identificador proporcionado en el JSON no sustituye la autorización. Los identificadores ajenos a un curso disponible reciben 404 o 403 según el caso.

## Procedimiento de privacidad

| Categoría de datos | Finalidad y acceso | Retención propuesta |
| --- | --- | --- |
| Cuenta institucional y matrícula | Identidad, habilitación de cursos y coordinación académica; titular y administración autorizada | Durante la relación académica y el plazo institucional/legal aplicable |
| Entregas, notas y retroalimentación | Evaluación y acreditación; titular, docente asignado y personal autorizado | Según el calendario institucional de conservación de expedientes |
| Sesiones, intentos, MFA y tokens | Protección de acceso; titular y personal de seguridad autorizado | Tokens/códigos según caducidad o consumo; registros de seguridad conforme al calendario aprobado |
| Auditoría de cambios | Investigación y responsabilidad; personal de seguridad autorizado | Plazo documentado por Seguridad y Privacidad según riesgos y obligaciones |

Estos plazos requieren aprobación de la institución. La eliminación de expedientes necesita esa decisión.

1. Recibir la solicitud del titular en Administración Académica o el canal de privacidad institucional. Registrar fecha, tipo de solicitud y medio de contacto; evitar datos innecesarios.
2. Verificar su identidad y, si corresponde, representación, sin solicitar contraseñas, códigos TOTP o códigos de respaldo.
3. Clasificar si requiere acceso, copia/exportación, rectificación, eliminación, oposición, portabilidad u otra solicitud. Consultar al responsable institucional antes de afectar notas, respaldos o registros sujetos a conservación.
4. Preparar la información limitada al titular y revisar que la exportación no incluya datos ajenos ni credenciales. Aplicar rectificaciones autorizadas y conservar evidencia de respuesta. Cuando corresponda eliminación, cubrir copias y respaldos de acuerdo con el calendario aprobado.
5. Entregar la respuesta por un canal seguro, registrar fecha, decisión, responsable y derecho de reclamación. Proteger los expedientes de solicitudes y eliminar los datos temporales una vez concluido el trámite.

La institución debe designar al responsable del tratamiento y, cuando aplique, al delegado, publicar el aviso de privacidad y confirmar los plazos legales con asesoría ecuatoriana. La revisión inicial se basa en el [marco normativo de la SPDP](https://www.spdp.gob.ec/marco-normativo/) y los [derechos de titulares](https://www.spdp.gob.ec/docs/proteccion-de-datos-personales/cuales-son-mis-derechos/). Es un procedimiento preliminar sujeto a revisión jurídica.

## Activación

1. Instalar las dependencias de requirements.txt.
2. Generar una clave Fernet con `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` en un entorno controlado. Guardarla en el gestor de secretos o configuración del servicio, fuera del repositorio. Configurar SAVIA_MFA_KEY con esa clave y conservar un respaldo cifrado; si se pierde, las claves MFA existentes no se podrán descifrar.
3. Ejecutar `python migrate.py` contra la base de SAVIA. La migración es aditiva e idempotente.
4. Reiniciar el servidor. Las sesiones privilegiadas anteriores deberán acceder otra vez y registrar MFA si no lo tenían.
5. Configurar correo institucional con SAVIA_SMTP_HOST, SAVIA_SMTP_PORT (587 por defecto), SAVIA_SMTP_FROM, SAVIA_SMTP_USER y SAVIA_SMTP_PASSWORD si se requiere autenticación. Para SMTPS configurar SAVIA_SMTP_SSL=1 (465 por defecto). Configurar SAVIA_PUBLIC_URL con el origen HTTPS de la aplicación. Sin SMTP se informa que el servicio de recuperación/verificación por correo no está habilitado.
6. Confirmar la matrícula MFA de todas las cuentas privilegiadas desde Seguridad y efectuar pruebas de cuentas, recuperación y entrega de correos con una dirección de prueba autorizada.

La fase queda operativamente completa cuando las cuentas privilegiadas terminen su registro MFA, se compruebe el correo institucional, se aprueben los procedimientos de recuperación y privacidad y se revise la matriz con el responsable de seguridad.

## Verificación técnica

La prueba de integración `verify_phase2.py` utiliza una base temporal con usuarios ficticios. Requiere SAVIA_TEST_SQL_CONNECTION con conexión a una instancia SQL Server de pruebas, sin nombre de base y con permiso de creación y eliminación de bases. Ejecutar `python verify_phase2.py`. La prueba elimina exclusivamente la base temporal que creó.
