#!/bin/bash
# Construye la ISO. Se ejecuta como root dentro de un contenedor debian:trixie (ver .github/workflows/iso.yml).
# Entradas: CONSOLA (carpeta de la consola), SALIDA (carpeta de resultados), FIRMA_CLAVE (opcional, PEM ed25519)
set -euo pipefail
[ -f /.dockerenv ] || { echo "Solo dentro del contenedor de construcción." >&2; exit 1; }
RAIZ=$(cd "$(dirname "$0")/.." && pwd)
CONSOLA=${CONSOLA:-$RAIZ/consola-prueba} SALIDA=${SALIDA:-$RAIZ/salida}
V=$(cat "$RAIZ/VERSION") OBRA=/obra
EDICION=${EDICION:-} E=$RAIZ/ediciones/${EDICION:-ninguna}   # vacío = edición normal
[ -z "$EDICION" ] || [ -f "$E/colores.sed" ] || { echo "No existe la edición $EDICION" >&2; exit 1; }
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -qy --no-install-recommends live-build librsvg2-bin openssl jq cpio xz-utils squashfs-tools xorriso ca-certificates fonts-b612 gcc libc6-dev

mkdir -p "$OBRA" "$SALIDA"; cd "$OBRA"
lb config --mode debian --distribution trixie --architectures amd64 \
	--archive-areas "main contrib non-free non-free-firmware" --security true --updates true \
	--binary-images iso-hybrid --bootloaders "grub-pc,grub-efi" --uefi-secure-boot enable \
	--debian-installer none --memtest none --initramfs live-boot --initsystem systemd \
	--apt-recommends false --firmware-chroot false --firmware-binary false --linux-flavours amd64 \
	--chroot-squashfs-compression-type zstd --chroot-squashfs-compression-level 19 \
	--iso-volume OS-VIVO --iso-application "OS $V" --iso-publisher "OS" --image-name os-streaming \
	--checksums sha256 --zsync false --cache false \
	--bootappend-live "boot=live"

rm -f config/package-lists/*
cp "$RAIZ"/live/paquetes/*.list.chroot config/package-lists/
mkdir -p config/hooks/normal config/includes.chroot_after_packages config/bootloaders/grub-pc
cp "$RAIZ"/live/ganchos/*.hook.* config/hooks/normal/; chmod +x config/hooks/normal/*os.hook* config/hooks/normal/*nombres*

I=config/includes.chroot_after_packages
cp -a "$RAIZ/sistema/." $I/
mkdir -p $I/usr/share/os-streaming   # git no guarda carpetas vacías
mkdir -p $I/opt/consola; cp -a "$CONSOLA/." $I/opt/consola/; rm -rf $I/opt/consola/{.git,.github,mac,pruebas}
if [ -x $I/opt/consola/tools/compilar_mezcla.sh ]; then ( cd $I/opt/consola && tools/compilar_mezcla.sh && test -s poderoso/_mezcla.so ); fi
# Siempre en 9001-9004, que es lo único que abre el firewall
{ echo OS_PANEL=1; if [ -d $I/opt/consola/poderoso ]; then echo "CONSOLA_OPCIONES=${EDICION:+--edicion $EDICION }--puerto-srt 9001"; fi; } > $I/usr/lib/os-streaming/consola.env
echo "$V" > $I/usr/lib/os-streaming/version
cp "$RAIZ/actualizacion.pub" $I/usr/lib/os-streaming/actualizacion.pub

if [ -n "$EDICION" ]; then
	cat "$E/estilo.css" >> $I/usr/lib/os-streaming/web/estilo.css
	sed -i -f "$E/colores.sed" $I/usr/lib/os-streaming/web/marca.svg $I/usr/share/plymouth/themes/os-streaming/os-streaming.script
fi
con_color() { if [ -n "$EDICION" ]; then sed -f "$E/colores.sed"; else cat; fi; }

# Imágenes del arranque, a partir del mismo logo
T=$I/usr/share/plymouth/themes/os-streaming; W=$I/usr/lib/os-streaming/web
rsvg-convert -w 300 "$W/marca.svg" -o $T/marca.png
luz() { printf '<svg xmlns="http://www.w3.org/2000/svg" width="22" height="22"><circle cx="11" cy="11" r="%s" fill="%s"/><circle cx="11" cy="11" r="6" fill="%s"/></svg>' "$1" "$2" "$3" | con_color | rsvg-convert -o "$4"; }
luz 7 '#50544b' '#121312' $T/luz-apagada.png
luz 10 '#6b4d1c' '#ffb43a' $T/luz-encendida.png
{ echo '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="1024" height="768"><rect width="1024" height="768" fill="#1c1d1b"/><g transform="translate(362 289) scale(1.25)">'
  sed -n '/<rect/,/<path/p' "$W/marca.svg"; echo '</g></svg>'; } | con_color > /tmp/arranque.svg
rsvg-convert /tmp/arranque.svg -o /tmp/arranque.png
cp /tmp/arranque.png $I/usr/share/os-streaming/

# El mismo menú para la USB y para el disco instalado
{ printf 'set etiqueta_sis=OS-USB-SIS\nset etiqueta_datos=OS-PERSIST\nset base=iso\n'; cat "$RAIZ/live/grub/comun.cfg"; } > config/bootloaders/grub-pc/grub.cfg
{ printf 'set etiqueta_sis=OS-SISTEMA\nset etiqueta_datos=OS-DATOS\nset base=a\n'; cat "$RAIZ/live/grub/comun.cfg"; } > $I/usr/share/os-streaming/grub-disco.cfg
cp /tmp/arranque.png config/bootloaders/grub-pc/

chown -R root:root config; find $I -type d -exec chmod 755 {} +; find $I -type f -exec chmod u=rwX,go=rX {} +
if [ -n "${SOLO_PREPARAR:-}" ]; then grub-script-check config/bootloaders/grub-pc/grub.cfg; echo "Preparación correcta"; exit 0; fi
lb build 2>&1 | tee "$SALIDA/construccion.log" | grep -E '^\[|^P:|^E:|^W:|rror' || true
ISO=$(ls os-streaming-amd64.hybrid.iso)

N="os-streaming${EDICION:+-$EDICION}-$V"
mv "$ISO" "$SALIDA/$N.iso"; cd "$SALIDA"
"$RAIZ/live/revisar-imagen.sh" "$N.iso" "$OBRA/chroot"
[ "$(stat -c %s "$N.iso")" -lt 2000000000 ] || { echo "La ISO supera el límite de 2 GB de Releases." >&2; exit 1; }
sha256sum "$N.iso" > "$N.iso.sha256"

# Manifiesto de actualización: ata la versión a la ISO y a cada archivo de arranque
S=$(cut -d' ' -f1 "$N.iso.sha256")
sumar() { sha256sum "$OBRA/binary/live/$1" | cut -d' ' -f1; }
jq -n --arg v "$V" --arg iso "$N.iso" --arg s "$S" --arg k "$(sumar vmlinuz)" --arg i "$(sumar initrd.img)" --arg q "$(sumar filesystem.squashfs)" \
	'{version:$v, iso:$iso, iso_sha256:$s, archivos:{vmlinuz:$k, "initrd.img":$i, "filesystem.squashfs":$q}}' > "$N.manifiesto.json"
if [ -n "${FIRMA_CLAVE:-}" ]; then "$RAIZ/live/firmar.sh" "$N.manifiesto.json" "$N.firma"; fi
ls -la "$SALIDA"
