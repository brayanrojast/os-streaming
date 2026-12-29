#!/bin/bash
# Revisa la imagen terminada: claves olvidadas, contraseñas, usuarios y servicios. Falla si algo no cuadra.
set -euo pipefail
ISO=$1 C=$2 mal=0
falla() { echo "FALLA: $*"; mal=1; }
echo "== Claves privadas y secretos"
while read -r f; do falla "clave privada en $f"; done < <(grep -rlE --binary-files=without-match -- '-----BEGIN ([A-Z]+ )?PRIVATE KEY-----' "$C"/{etc,opt,root,home,srv,var,usr/lib/os-streaming,usr/local,usr/share/os-streaming} 2>/dev/null || true)
while read -r f; do falla "posible credencial en $f"; done < <(grep -rlE --binary-files=without-match 'gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|rtmps?://[^ ]*/[A-Za-z0-9]{4}-[A-Za-z0-9]{4}-' "$C"/{etc,opt,root,srv,var,usr/lib/os-streaming} 2>/dev/null || true)
[ -z "$(ls -A "$C/etc/NetworkManager/system-connections")" ] || falla "hay redes guardadas"
[ -z "$(find "$C/opt/consola" -name '.git' -o -name 'id_*' -o -name '*.pem' | head -1)" ] || falla "restos del repositorio en la consola"
echo "== Contraseñas"
awk -F: '$2 !~ /^[!*]/ {print $1}' "$C/etc/shadow" | while read -r u; do echo "$u"; done | grep . && falla "usuarios con contraseña o sin bloqueo"
echo "== Usuarios"
for u in consola:971 pantalla:972 panel:973; do grep -q "^${u%:*}:[^:]*:${u#*:}:" "$C/etc/passwd" || falla "UID de $u"; done
id_sudo=$(ls "$C/usr/bin/sudo" 2>/dev/null || true); [ -z "$id_sudo" ] || falla "sudo instalado"
echo "== SSH"; [ ! -e "$C/usr/sbin/sshd" ] || falla "servidor SSH instalado"
echo "== Escritura ajena en archivos del sistema"
[ -z "$(find "$C/usr/lib/os-streaming" "$C/opt/consola" "$C/etc/systemd" \( -perm -o+w -o ! -user root \) ! -type l | head -1)" ] || falla "permisos inseguros"
for u in sleep.target suspend.target getty@.service debug-shell.service; do [ "$(readlink "$C/etc/systemd/system/$u")" = /dev/null ] || falla "$u no está anulado"; done
[ -f "$C/etc/machine-id" ] && [ ! -s "$C/etc/machine-id" ] || falla "machine-id debe quedar vacío"
echo "== ISO: $(stat -c %s "$ISO") bytes"
exit $mal
