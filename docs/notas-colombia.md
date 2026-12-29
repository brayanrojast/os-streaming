**OS, edición La poderosa Colombia.** Un sistema basado en Debian que se enciende directo en la consola de producción, con las escenas, rótulos, mosca y transiciones de La poderosa Colombia.

- Recibe hasta 4 iPhones por SRT, mezcla, pone gráficas, graba y transmite. Arranca siempre en 1080p30.
- Graba la ISO en una USB de 8 GB o más: [instrucciones para macOS](https://github.com/brayanrojast/os-streaming/blob/main/docs/usb-macos.md).
- Funciona sin tocar el disco interno. Instalar es una opción aparte con doble confirmación.
- `.manifiesto.json` y `.firma` solo hacen falta para actualizar desde el propio sistema.
- **1080p30 necesita un equipo con aceleración de video.** Míralo en Ajustes › Sistema; si el equipo va justo, OS lo avisa.
- Probada en QEMU, que no demuestra rendimiento de video: aún no se ha medido en un equipo real. NVIDIA no está incluida.
- A 1366x768 hay que bajar un poco para ver los controles de audio; a 1920x1080 se ve completa.
- Un Mac con chip T2 (2018 a 2020) no es compatible: Debian no trae los controladores de su teclado, trackpad, sonido ni Wi-Fi.
