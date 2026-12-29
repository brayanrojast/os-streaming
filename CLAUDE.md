# OS: sistema para streamers

Imagen Debian estable (trixie, amd64) que arranca directo en una consola de producción. Todo en español.
La consola es OTRO proyecto: aquí solo va el sistema que la rodea. No escribir otro mezclador.

## REGLA DE LA RAM (VPS compartido: 4 núcleos, 8 GB, servicios en producción y otro Claude)
- Toda prueba, instalación grande, Chromium o compilación se corre con `herramientas/con-cuidado.sh ORDEN`.
  Comprueba **antes** RAM disponible ≥ 2500 MB, carga de 1 min < 3 y ≥ 8 GB libres; usa
  `flock /tmp/pruebas-pesadas.lock nice -n 15`; y detiene solo su propia prueba si quedan < 1000 MB.
- Si sale con código 75 no se corre: seguir escribiendo código y reintentar a los 5 minutos.
- Imprimir los valores no es comprobarlos: no lanzar pruebas fuera de ese guion.
- La ISO y QEMU **nunca** en el VPS: van en GitHub Actions.
- Trabajar solo en esta carpeta (máx. 3 GB). No tocar contenedores, puertos, bases de datos ni procesos ajenos. Nada de `docker prune`.

## Repositorio público
Lo es desde el 2026-12-29, a petición del dueño, para tener Actions gratis. Por tanto:
- Nada privado en commits, registros, artefactos ni ISO. `secretos/` está ignorado y contiene la clave que firma las actualizaciones.
- Una consola de un repositorio privado quedaría publicada dentro de la ISO: consultarlo antes de integrarla.

## Contrato con la consola
`./iniciar-linux.sh`, 127.0.0.1:8800, 200 en `GET /salud`, variables `OBS_DATOS` y `OBS_VIDEOS`. Se fija en `consola.fija`
(commit o etiqueta, nunca rama). Extensión pedida: `/salud` devuelve `{"transmitiendo":bool,"grabando":bool}`; si falta, el
sistema no sabe si hay emisión y **no** permite actualizar ni instalar. Debe dejarse incrustar en un iframe de 127.0.0.1:8801.

## Ediciones y clave de YouTube
- `ediciones/colombia`: solo colores del sistema (panel, logo, arranque). Las escenas, rótulos, mosca y cortinillas van en la consola
  (`--edicion colombia`). No duplicarlas aquí. Se arranca con `--puerto-srt 9001`: el firewall sigue abriendo solo 9001-9004.
- `el-poderoso-obs-mac` es público desde el 2026-12-29: la deploy key (`CONSOLA_DEPLOY_KEY`) ya no hace falta.
- De la consola se copian solo los archivos del commit fijado (nunca su carpeta: tiene claves y temporales sin seguimiento).
- El 2026-12-29 el dueño autorizó publicar en este repositorio público una ISO con el código de la consola y el material de la edición Colombia.
  Ese día dio también 5 construcciones completas más, para esa edición (las 5 de la v0.1.0 están gastadas). Usadas: 2.
- La clave de YouTube de prueba (`secretos/youtube.clave`) la comparte el otro Claude: preguntarle antes de cada uso y avisarle al terminar.
  Se emite solo con `herramientas/probar-youtube.py`; nunca poner la clave en argumentos, registros ni GitHub.

## Decisiones
- **Discos internos**: `sistema/usr/lib/live/boot/9999-os-streaming` sustituye `find_livefs`. El original monta todos los discos si
  la USB tarda, y montar un ext4 con el diario sucio escribe en él. La prueba usa un disco así y exige 0 escrituras.
- **La USB se monta por loop**: montar el disco entero impediría abrir la partición de persistencia de la misma memoria.
- **Persistencia por carpetas** (estado, redes, videos), no de todo el sistema: así una actualización cambia la imagen completa.
- **Etiquetas distintas** para USB (`OS-USB-SIS`, `OS-PERSIST`) y disco (`OS-SISTEMA`, `OS-DATOS`): nunca se mezclan.
- **Actualizar** = ranuras a/b, manifiesto firmado con ed25519; GRUB vuelve solo a la anterior si la nueva no se confirma.
- **Usuarios**: `consola` (971), `pantalla` (972, navegador), `panel` (973). Solo `panel` habla con `os-admin`, que tiene una lista cerrada.
- Sin live-config: crearía un usuario con contraseña conocida.
- **Un solo PipeWire**, el de `consola` (`ConditionUser` en las unidades de usuario). Antes la sesión de `pantalla` abría otro y, según
  quién llegara primero, no había sonido (le pasa a la v0.1.0). El navegador entra por `/run/os-sonido/native`.
- **Codificador**: se codifica, decodifica y mira la imagen en cada arranque. `GST_VA_ALL_DRIVERS=1` porque GStreamer ignora por
  defecto el controlador i965, el único que sirve para Haswell.
- **Siempre 1080p30** (petición del dueño, 2026-12-29): OS elige el codificador, nunca baja la resolución; si el equipo va justo, avisa.
  Los QR piden 1080p30 a 6 Mbps a los iPhones.
- Una consola colgada (sin responder) **no** se reinicia sola: podría cortar una emisión en curso. Una que se cierra, sí.
- **Gráfica**: solo se usa con controladores i915, xe, amdgpu, radeon o nouveau; el resto dibuja por CPU. El latido del navegador sale
  de `requestAnimationFrame`: si la imagen se congela con el monitor encendido, se reinicia la pantalla sin gráfica (`/run/os-streaming/sin-gpu`).
- **QEMU no prueba el camino con gráfica real**: sus tarjetas virtuales dibujan por CPU. Eso solo se comprueba en un PC.
- GRUB: en BIOS hay que cargar `part_gpt` y `ext2` a mano; con Secure Boot, la fuente se pide por nombre y se quita `fs.lst`.
- La 0.2.0 Colombia se publicó a mano desde su borrador con la etiqueta `colombia-v0.2.0`: una etiqueta `v*` lanzaría otra construcción.
- Para la 0.2.1: fijar la consola en `78d74f7` o posterior (consulta la red una vez cada 6 s, no 16 por segundo) y el ajuste a 1366x768.
- `gh release create --target` falla con 403 si los workflows cambiaron después de ese commit: no usarlo.
- Las luces de cámara salen de contadores del firewall, sin depender de la consola.
- El agente de pruebas entra por credenciales SMBIOS de QEMU: la ISO no lleva ninguna puerta de depuración.

## Comandos
- Unitarias: `herramientas/con-cuidado.sh python3 -W ignore -m unittest discover -s pruebas/unidad`
- ISO: `gh workflow run iso.yml` o etiqueta `v*`. Repetir solo las pruebas: `gh workflow run pruebas.yml -f borrador=... -f escenario=...`
