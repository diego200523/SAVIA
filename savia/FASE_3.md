# Fase 3 — archivos, API e integridad de datos

## Archivos de entrega

- Se aceptan PDF de hasta 5 MiB. Se comprueba la extensión, el tipo de contenido, la firma y el final del archivo. El inspector usa pikepdf/QPDF en un proceso separado con un máximo de 384 MiB de memoria, 25 segundos, 500 páginas, 64 MiB por flujo decodificado, 256 MiB acumulados y un límite de 40 millones de píxeles por imagen interna; también limita el número de objetos visitados.
- Se rechazan documentos cifrados, dañados, con JavaScript, adjuntos internos, acciones de ejecución, elementos multimedia activos y otros mecanismos de contenido activo. Los enlaces web permitidos pasan validación.
- El antimalware local analiza el mismo archivo temporal que se inspecciona y almacena. En Windows se usa Microsoft Defender; en otras plataformas puede configurarse ClamAV. Ante un análisis incompleto o un motor indisponible se rechaza la nueva carga.
- El archivo se conserva como datos binarios privados en SQL Server. Se asigna una clave aleatoria de 48 caracteres hexadecimales y un SHA-256. El nombre original se normaliza para mostrarlo al usuario. Los temporales se eliminan al terminar la inspección.
- La descarga requiere sesión y permiso sobre el curso y la entrega. Se sirve como PDF adjunto, con desactivación de caché, MIME explícito y verificación del hash. Una entrega bloqueada queda conservada para revisión, sin acceso de descarga.
- Los PDF importados conservan sus bytes. El script de mantenimiento review_existing_pdfs.py inspecciona los pendientes, registra el resultado y asigna metadatos. También se puede inspeccionar un PDF anterior en su primera descarga autorizada.

## Límites

| Recurso | Límite |
| --- | --- |
| PDF individual | 5 MiB |
| Archivos por estudiante | 50 MiB y máximo 100 archivos, descontando el archivo reemplazado |
| Entregas | 10 por estudiante y 30 por IP cada 10 minutos |
| Descargas PDF | 60 por usuario y 150 por IP cada 10 minutos |
| Operaciones autenticadas de escritura | 120 por cuenta y 300 por IP cada 10 minutos |
| Operaciones de entrega concurrentes | Una por estudiante |
| Inspección antimalware concurrente | Una por base de datos |
| Cuerpo JSON | 64 KiB |
| Solicitud multipart | 6 MiB y 10 partes |

Los límites de operaciones usan transacciones independientes de SQL Server para conservar los intentos rechazados. Los bloqueos de aplicación de SQL Server coordinan las instancias conectadas a la misma base. Los límites de frecuencia son ventanas fijas de diez minutos; las operaciones simultáneas se rechazan con 429 y pueden reintentarse.

## API y datos

Los JSON mal formados, duplicados, demasiado grandes o con números no finitos se rechazan. La API valida el tipo de contenido correspondiente al endpoint y devuelve errores JSON consistentes. Los errores internos no exponen consultas ni trazas al usuario. Los textos académicos se representan con textContent. Los nuevos enlaces de recursos deben ser HTTP o HTTPS válidos, sin credenciales incrustadas. Los enlaces antiguos inválidos se muestran como texto.

Se añadieron restricciones de tamaño de archivos, rangos de notas, duración de lecciones y posiciones. El servidor revalida sesión, rol, matrícula y cuota antes de escribir una entrega. La aplicación usa transacciones, bloqueos de actualización por fila y restricciones únicas para evitar entregas duplicadas. Cada entrega tiene una versión binaria de SQL Server. La interfaz envía esa versión al reemplazar una entrega o guardar una calificación para detectar datos desactualizados; las operaciones anteriores sin versión conservan su validación transaccional.

La política de seguridad de contenido permite recursos, scripts, estilos y conexiones del mismo origen y bloquea los demás por defecto. Prohíbe scripts y estilos inline, objetos o marcos externos. Las respuestas API y PDF son privadas y no almacenables en caché. En producción se debe comprobar HTTPS, HSTS y las cabeceras de la infraestructura real.

## Migración y verificación

1. Instalar requirements.txt y ejecutar migrate.py. La migración 003_files_api.sql añade columnas, restricciones e índices sin eliminar registros.
2. Microsoft Defender utiliza automáticamente el ejecutable instalado en Windows. Se puede indicar la ruta en SAVIA_PDF_SCANNER. Para ClamAV, configurar SAVIA_PDF_SCAN_ENGINE=clamav y la ruta del ejecutable clamscan si no está en PATH. Un motor no disponible impide nuevas cargas y verificaciones pendientes.
3. Ejecutar review_existing_pdfs.py con la conexión SQL de SAVIA para revisar los adjuntos anteriores.
4. Reiniciar la aplicación. Configurar en Waitress un máximo de 6 MiB por cuerpo, 16 KiB de cabeceras y 60 segundos de inactividad de conexión.
5. Ejecutar verify_phase2.py y verify_phase3.py en una base temporal aislada con SAVIA_TEST_SQL_CONNECTION. Las pruebas comprueban permisos, firmas, archivos dañados, cifrados, contenido activo, rechazo de un análisis no satisfactorio, cuotas, concurrencia, versiones de entrega, descarga privada, integridad, tipos MIME, JSON y cabeceras.

La tabla schema_migrations almacena una versión y hash de cada script aplicado. Cualquier corrección posterior a la aplicación de una migración se añade en una nueva versión. Ante una incidencia, se debe restaurar un respaldo validado en una base separada, comprobar la integridad y planificar el retorno al servicio.

Referencias: [OWASP File Upload](https://cheatsheetseries.owasp.org/cheatsheets/File_Upload_Cheat_Sheet.html), [OWASP REST Security](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html), [OWASP CSP](https://cheatsheetseries.owasp.org/cheatsheets/Content_Security_Policy_Cheat_Sheet.html) y [Microsoft Defender](https://learn.microsoft.com/en-us/defender-endpoint/command-line-arguments-microsoft-defender-antivirus).

## Lista de verificación ASVS 5.0

| Control de referencia | Evidencia y estado local |
| --- | --- |
| V5.1.1, definición de formato y límites | PDF, tamaño, flujo decodificado, pasos de inspección y tratamiento de bloqueos documentados. |
| V5.2.1–V5.2.2, tamaño y validación del contenido | Prueba de PDF válido, firma incorrecta, PDF dañado, cifrado y activo, más límites de tamaño. |
| V5.2.3 y V5.2.5, archivos de compresión | La API rechaza archivos ZIP y otros contenedores; se limitan los flujos comprimidos internos del PDF. |
| V5.2.4, cuota y número de archivos | 50 MiB y 100 archivos, probados con umbrales reducidos en la base de prueba. |
| V5.2.6, dimensiones de imágenes | Límite de píxeles para imágenes internas identificadas por el inspector. |
| V5.3.1–V5.3.3, almacenamiento y rutas | SQL Server privado y temporales con nombres generados. Se comprobó que la clave no permite acceder por /static. |
| V5.4.1–V5.4.3, descarga y antimalware | Cabecera de descarga, normalización del nombre, autorización de objeto, análisis Defender y hash verificados. |
| V4, API y servicios web | Tipos MIME, JSON, límites, errores controlados y CSRF probados; falta verificar la infraestructura del dominio productivo. |
| V1 y V3, codificación y seguridad web | Consultas parametrizadas, texto seguro, URLs validadas y CSP con pruebas de navegador. |

Esta revisión cubre los requisitos seleccionados para los archivos y la API de SAVIA en desarrollo. La validación independiente, el análisis de la configuración en el dominio real y el aislamiento de producción del inspector mediante una cuenta de servicio restringida y sin red quedan pendientes de despliegue. [ASVS 5.0 — manejo de archivos](https://github.com/OWASP/ASVS/blob/master/5.0/en/0x14-V5-File-Handling.md).
