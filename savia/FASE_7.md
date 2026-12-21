# Fase 7 — Servicios académicos

El diseño anterior de SAVIA se extiende a las nuevas secciones con la paleta azul oscuro, crema, blanco y terracota. SQL Server almacena todos los registros y aplica restricciones de integridad. El alcance se verifica en el servidor en cada operación.

| Servicio | Flujo disponible |
| --- | --- |
| Biblioteca | Materiales existentes y recursos publicados por docentes, búsqueda por curso, tema y formato, historial de versiones y control de modificaciones concurrentes. |
| Tutorías | Horarios, cupos, solicitudes, aceptación, rechazo, cancelación, registro de asistencia y acuerdos de seguimiento. Los horarios confirmados aparecen en Calendario. |
| Foros | Conversaciones por curso con respuestas, reportes, cierre, moderación y rastro de auditoría. |
| Mensajes | Comunicación privada docente-estudiante dentro del curso, mensajes leídos, reportes y revisión administrativa de mensajes reportados. |
| Evaluaciones | Cuestionarios de opción múltiple, fechas de cierre, un intento, puntuación en servidor, resultados y reutilización de preguntas de evaluaciones anteriores. |
| Asistencia | Estado por fecha y estudiante, consulta propia o por curso asignado, correcciones auditadas e indicador docente de ausencias reiteradas para seguimiento. |
| Soporte | Crear solicitudes, categorizar, conversar, asignar mediante atención, resolver o reabrir y consultar estado. |
| Operaciones masivas | Importar matrículas de hasta 100 filas con previsualización, validación, confirmación y reautenticación. Exportar notas de actividades como CSV con autorización y auditoría. |

## Permisos

- El estudiante consulta sus cursos matriculados, sus solicitudes, mensajes privados, asistencia, resultados y materiales permitidos.
- El docente crea contenido únicamente en sus cursos asignados, modera sus foros y gestiona asistencia, tutorías y cuestionarios de dichos cursos.
- Administración puede revisar solicitudes de soporte, reportes de mensajes y operaciones de matrícula. Los mensajes privados se muestran a su remitente y destinatario; la revisión administrativa se limita a mensajes reportados.
- Superadministración conserva su consola de Seguridad y las funciones administrativas existentes.
- Se rechazan enlaces web inválidos, intentos repetidos, acceso a objetos de cursos ajenos, sobreasignación de cupos y archivos CSV inválidos. Las decisiones importantes quedan auditadas.

## Importar matrículas

El CSV debe tener este encabezado de dos columnas. La vista previa distingue matrículas existentes y nuevas; confirmar revalida el archivo y la base en una transacción.

```csv
course_code,student_email
CODIGO-CURSO,estudiante@institucion.edu
```

La referencia del ejemplo debe reemplazarse por códigos y correos existentes. Desde Calificaciones, docentes y administración pueden descargar un CSV de notas de actividades.

## Evidencia y pendientes

verify_phase67.py utiliza cuentas ficticias de estudiante, docente, administrador y superadministrador para verificar las operaciones, permisos y privacidad. verify_browser.cjs recorre los nuevos módulos y los flujos de administración y seguridad.

Quedan para una ampliación posterior las rúbricas detalladas, bancos editables independientes, intentos configurables, fechas programadas de apertura, recordatorios externos con correo institucional, importación de creación masiva de cuentas/cursos y otros formatos de evaluación. La validación de prioridades con usuarios, el uso real y la revisión de privacidad institucional se realizarán cuando exista el ambiente universitario. SQL Server está activo en el entorno local.

## Gestión administrativa del catálogo

Administración y Superadministración disponen de una vista consolidada de materias, matrículas, lecciones, entregas pendientes, evaluaciones y enlaces a los servicios académicos. Las dos cuentas privilegiadas pueden editar el nombre, descripción, categoría, período y docente responsable de una materia, así como archivar y reactivar el curso. Al archivar se conserva el historial de estudiantes, lecturas, trabajos y notas en modo de consulta. El cambio de docente o archivo exige cancelar o finalizar tutorías activas; Administración puede cancelar horarios futuros con reautenticación y auditoría.

Los perfiles privilegiados también pueden actualizar el nombre y departamento de cuentas gestionables, además del rol y estado. La gestión de superadministradores sigue reservada a un superadministrador. La creación de contenido académico y la calificación corresponden al docente asignado; la supervisión administrativa accede a todos los cursos sin asumir ese rol. Las operaciones sensibles nuevas requieren autenticación reciente.

Las pruebas de verify_phase67.py comprueban acceso administrativo, archivo y reactivación, modificación de cuentas, cambio de docente, cancelación de tutorías, preservación de historial y restricciones de otros roles. verify_browser.cjs verifica la edición desde ambos perfiles privilegiados.
