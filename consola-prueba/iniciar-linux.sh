#!/bin/sh
# Consola provisional: cumple el contrato (127.0.0.1:8800, /salud, OBS_DATOS, OBS_VIDEOS) y nada más.
cd "$(dirname "$0")" && exec python3 -I servidor.py
