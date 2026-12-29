#!/bin/sh
# Perfil en memoria: un cierre brusco nunca deja avisos ni pestañas viejas.
set -u
perfil=/run/pantalla-hogar/perfil
rm -rf "$perfil"; mkdir -p "$perfil"
i=0
while [ $i -lt 60 ]; do
	python3 -I -c 'import socket;socket.create_connection(("127.0.0.1",8801),1)' 2>/dev/null && break
	i=$((i + 1)); sleep 0.5
done
extra=
[ -n "${OS_SIN_GPU:-}" ] && extra="--disable-gpu"
# shellcheck disable=SC2086
exec /usr/bin/chromium --kiosk --ozone-platform=wayland --user-data-dir="$perfil" \
	--no-first-run --no-default-browser-check --password-store=basic --disable-sync \
	--disable-session-crashed-bubble --disable-infobars --disable-pinch \
	--overscroll-history-navigation=0 --disable-features=Translate,MediaRouter,GlobalMediaControls \
	--autoplay-policy=no-user-gesture-required --disk-cache-size=33554432 \
	--renderer-process-limit=3 --disable-background-networking --lang="${LANG%%.*}" \
	$extra http://127.0.0.1:8801/
