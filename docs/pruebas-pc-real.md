# Lista de pruebas en el PC real

Intel i5-4590S, 4 GB de RAM, gráfica integrada HD 4600, con Linux Mint instalado que **no se debe tocar**.
Para no arriesgar nada, no uses «Instalar en un disco» ni elijas el disco interno para grabar. Lo más seguro es
desconectar el cable del disco de Mint durante las primeras pruebas.

## 0. Antes, en Mint
- [ ] Apágalo por completo (no suspender ni hibernar).
- [ ] Opcional: anota `sudo dumpe2fs -h /dev/sda2 | grep -E "Mount count|Last write"` (cambia sda2 por tu partición).

## 1. Arranque
- [ ] Menú de arranque del PC (F12, F11, F9 o Esc) y elige la USB. Prueba la entrada UEFI y la normal.
- [ ] Se ve el logo, sin letras de Linux. Anota los segundos hasta el asistente.
- [ ] Si queda en negro: reinicia, pulsa Esc al empezar y elige «video básico». Anota cuál funcionó.
- [ ] Completa el asistente. En el último paso usa «Guardar en esta USB» (16 GB o más) y reinicia.
- [ ] Tras reiniciar, abre la consola sin repetir el asistente.

## 2. Red
- [ ] Con cable: Ajustes › Red muestra una IP.
- [ ] Sin cable: aparece tu Wi-Fi, conecta, y una clave mala dice que no es correcta.
- [ ] En una red de 2,4 GHz sale el aviso; en 5 GHz no.

## 3. Audio
- [ ] Ajustes › Sonido: «Probar» suena por audífonos y por HDMI. El volumen cambia y se conserva al reiniciar.
- [ ] El micrófono aparece en la lista.

## 4. Aceleración de video (la duda más importante de este equipo)
- [ ] Ajustes › Sistema › Codificador. Anota la línea completa.
      «Aceleración de video funcionando» = `vah264enc`. «Codifica el procesador» = x264; también sirve, pero gasta más CPU.
- [ ] Abre «Ver diagnóstico» y saca una foto de «Aceleración de vídeo» y «Codificador».

## 5. Temperatura
- [ ] Ajustes › Sistema muestra los grados en reposo: ____ °C.
- [ ] Tras 15 minutos con dos iPhones: ____ °C (avisa a 85, preocupa a 95).

## 6. Una hora con 2 iPhones a 1080p30 (con la consola real)
- [ ] iPhones en 5 GHz, cada uno con su código QR (cámaras 1 y 2), conectados al cargador.
- [ ] Graba en un disco USB externo o en la USB con espacio guardado durante 60 minutos.
- [ ] Cada 15 minutos anota procesador, temperatura y cortes: __ / __ / __ / __
- [ ] Sincronía labial al minuto 1 y al 59: da una palmada frente a las dos cámaras.
- [ ] La grabación abre completa en otro equipo.
- [ ] Desconecta un iPhone 10 segundos: avisa y vuelve solo.

Este punto necesita la edición Colombia (0.2.0 o posterior): la consola provisional de la 0.1.0 no mezcla ni graba.

## 7. Después, en Mint
- [ ] Mint arranca normal. Si anotaste los valores del punto 0, «Mount count» solo sube por el propio arranque de Mint.
