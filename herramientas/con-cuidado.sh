#!/bin/bash
# Única forma permitida de correr pruebas en el VPS:  herramientas/con-cuidado.sh ORDEN...
# Comprueba RAM, carga y disco; usa el candado compartido; detiene SOLO su propia prueba si falta memoria.
# Sale con 75 si ahora no se puede (volver a intentar en 5 minutos).
set -u
disponible() { awk '/^MemAvailable/ {print int($2/1024)}' /proc/meminfo; }
revisar() {
	local ram carga disco
	ram=$(disponible); carga=$(cut -d' ' -f1 /proc/loadavg); disco=$(df -BG --output=avail / | tail -1 | tr -dc 0-9)
	echo "RAM disponible: ${ram} MB · carga: ${carga} · disco libre: ${disco} GB" >&2
	[ "$ram" -ge 2500 ] && [ "$disco" -ge 8 ] && awk -v c="$carga" 'BEGIN{exit !(c<3)}'
}
revisar || { echo "NO SE CORRE: fuera de los límites." >&2; exit 75; }
exec 9>/tmp/pruebas-pesadas.lock
flock -w 600 9 || { echo "NO SE CORRE: el otro Claude tiene el candado." >&2; exit 75; }
revisar || { echo "NO SE CORRE: cambió mientras se esperaba el candado." >&2; exit 75; }
setsid nice -n 15 "$@" 9>&- &
hijo=$!
trap 'kill -- -$hijo 2>/dev/null' INT TERM
while kill -0 $hijo 2>/dev/null; do
	if [ "$(disponible)" -lt 1000 ]; then
		echo "DETENIDA: quedan menos de 1000 MB disponibles." >&2
		kill -- -$hijo 2>/dev/null; sleep 3; kill -9 -- -$hijo 2>/dev/null; exit 75
	fi
	sleep 0.5
done
wait $hijo
