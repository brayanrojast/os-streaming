#!/bin/bash
# Firma un manifiesto con la clave ed25519 de FIRMA_CLAVE y comprueba el resultado con la clave pública.
set -euo pipefail
clave=$(mktemp); trap 'rm -f "$clave"' EXIT
printf '%s\n' "$FIRMA_CLAVE" > "$clave"
openssl pkeyutl -sign -inkey "$clave" -rawin -in "$1" -out "$2"
openssl pkeyutl -verify -pubin -inkey "$(dirname "$0")/../actualizacion.pub" -rawin -in "$1" -sigfile "$2"
