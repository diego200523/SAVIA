# Fase 6 — Accesibilidad y experiencia académica

## Mejoras implementadas

- Navegación con enlace de salto al contenido, enfoque de encabezado al cambiar de sección y cierre del menú móvil mediante Escape con devolución del foco.
- Las pestañas de curso utilizan nombres, estados seleccionados y paneles asociados. Se recorren con flechas, Inicio y Fin. El foco visible se conserva también sobre el fondo oscuro.
- Formularios con etiquetas, diálogos de identidad con nombre accesible, errores anunciados mediante región de alerta, tablas desplazables con teclado y adaptación a preferencias de movimiento reducido.
- Preferencias por cuenta para próximas actividades, avisos recientes y recordatorios académicos; se almacenan en SQL Server. Los avisos de seguridad siguen disponibles en Perfil.
- Paleta de cuatro colores de SAVIA aplicada a módulos nuevos. Los contrastes calculados para combinaciones principales son azul/crema 13,79:1, azul/blanco 15,22:1, terracota/crema 4,86:1 y terracota/blanco 5,37:1.

## Comprobaciones realizadas

verify_browser.cjs recorre el inicio de sesión, navegación, evaluaciones, búsqueda de biblioteca, foros, asistencia, soporte, mensajería, preferencias, pestañas mediante teclado y menú móvil a 360 px. Se comprueban estados de foco y errores JavaScript. verify_phase67.py también verifica el aislamiento de las preferencias por cuenta.

Se necesita una evaluación manual con lector de pantalla, zoom real, conexión lenta y dispositivos físicos, además de tareas observadas con estudiantes y docentes, para cerrar toda la fase WCAG 2.2 AA.
