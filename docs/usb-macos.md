# Grabar OS en una USB desde macOS

Hace falta una USB de 8 GB o más (16 GB o más para guardar ajustes y poder actualizar). **Se borra completa.**

## Con balenaEtcher
Abre Etcher, elige la ISO, elige la USB y pulsa Flash. Si macOS dice que no puede leer el disco, pulsa «Expulsar».

## Con la Terminal
1. Comprueba la descarga (tiene que decir `OK`):
   ```
   cd ~/Downloads && shasum -a 256 -c os-streaming-VERSION.iso.sha256
   ```
2. Conecta la USB y busca su número, por ejemplo `disk4`. Comprueba el tamaño: tiene que decir `external, physical`.
   ```
   diskutil list external physical
   ```
3. Cambia `N` por ese número en las dos órdenes. Un número equivocado borra otro disco.
   ```
   diskutil unmountDisk /dev/diskN
   sudo dd if=os-streaming-VERSION.iso of=/dev/rdiskN bs=4m status=progress
   ```
4. Al terminar: `diskutil eject /dev/diskN`. Si macOS ofrece «Inicializar» el disco, elige «Ignorar».
