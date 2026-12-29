Primera versión de prueba de OS, un sistema basado en Debian que se enciende directo en una consola de producción.

**Lleva una consola provisional** («Consola de prueba»): todavía no mezcla, graba ni transmite.

- Graba la ISO en una USB de 8 GB o más: [instrucciones para macOS](https://github.com/brayanrojast/os-streaming/blob/main/docs/usb-macos.md).
- Funciona sin tocar el disco interno. Instalar es una opción aparte con doble confirmación.
- `.manifiesto.json` y `.firma` solo hacen falta para actualizar desde el propio sistema.
- Probada en QEMU (UEFI con Secure Boot y BIOS). El rendimiento de video aún no se ha medido en un equipo real. NVIDIA no está incluida.
