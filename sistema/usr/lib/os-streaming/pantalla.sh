#!/bin/sh
# Abre Cage. Sin GPU utilizable (o si la GPU falla dos veces seguidas) dibuja por CPU.
set -u
fallos=/run/pantalla-hogar/fallos
n=$(cat "$fallos" 2>/dev/null || echo 0)
gpu=si
ls /dev/dri/renderD* >/dev/null 2>&1 || gpu=no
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
