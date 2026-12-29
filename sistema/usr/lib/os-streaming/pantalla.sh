#!/bin/sh
# Abre Cage. Sin GPU utilizable (o si la GPU falla dos veces seguidas) dibuja por CPU.
set -u
# Un navegador colgado sobrevive al reinicio del servicio (vive en su propia sesión) y se quedaría con la memoria
pkill -KILL -u "$(id -u)" -f '^/usr/lib/chromium/' 2>/dev/null
fallos=/run/pantalla-hogar/fallos
n=$(cat "$fallos" 2>/dev/null || echo 0)
gpu=no
# Solo cuentan las gráficas con aceleración de verdad: las de las máquinas virtuales también dicen ser GPU
for d in /sys/class/drm/renderD*/device/driver; do
	case "$(basename "$(readlink -f "$d")")" in i915|xe|amdgpu|radeon|nouveau) gpu=si;; esac
done
# Lo pone el vigilante si la imagen dejó de moverse usando la gráfica
[ -e /run/os-streaming/sin-gpu ] && gpu=no
[ "$n" -ge 2 ] && gpu=no
if [ "$gpu" = no ]; then
	export WLR_RENDERER=pixman OS_SIN_GPU=1
fi
inicio=$(date +%s)
/usr/bin/cage -d -- /usr/lib/os-streaming/navegador.sh
codigo=$?
if [ $(( $(date +%s) - inicio )) -lt 12 ]; then echo $((n + 1)) > "$fallos"; else echo 0 > "$fallos"; fi
# Si ya se dibujaba por CPU, se queda así
[ "$n" -ge 2 ] && echo 2 > "$fallos"
exit "$codigo"
