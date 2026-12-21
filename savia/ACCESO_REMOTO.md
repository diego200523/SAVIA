# SAVIA en computadora y teléfono

La misma aplicación incluye diseño adaptable para teléfonos y computadoras. La base académica permanece en SQL Server. Las verificaciones de navegador recorren todas las secciones a 360 y 390 píxeles.

## Acceso

- Computadora que aloja SAVIA: http://127.0.0.1:4000/
- Acceso remoto temporal: la dirección HTTPS asignada al iniciar el túnel.

El segundo enlace utiliza un túnel HTTPS hacia un servidor separado que escucha únicamente en 127.0.0.1:4001. Solicita una clave privada de acceso antes de mostrar el formulario institucional. Después se utilizan las cuentas habituales de SAVIA, incluyendo MFA administrativo.

La clave privada está en el archivo remote-access.txt dentro de la carpeta SAVIA de LOCALAPPDATA. Se utiliza el usuario de acceso savia en el primer diálogo del navegador. La clave y la clave MFA se conservan fuera del repositorio.

La computadora que aloja el servidor debe estar encendida y conectada a Internet. El enlace temporal cambia al reiniciar el túnel. Para una dirección fija y disponibilidad independiente de la computadora será necesario configurar un dominio y alojamiento permanente.

## Verificación

- URL externa HTTPS y cabecera HSTS comprobadas.
- Respuesta 401 desde Internet sin la clave privada.
- Respuesta 200 en la interfaz con clave privada y respuesta 401 en datos académicos sin sesión.
- Conexión a SQL Server verificada a través del enlace remoto.
- Prueba del formulario de acceso desde un navegador móvil emulado de 390 píxeles.

## Referencias técnicas

- [Túneles temporales de Cloudflare](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
- [Waitress detrás de un proxy](https://docs.pylonsproject.org/projects/waitress/en/stable/reverse-proxy.html)
