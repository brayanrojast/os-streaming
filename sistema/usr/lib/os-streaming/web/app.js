"use strict";
const FICHA = document.querySelector("meta[name=os-ficha]").content;
const $ = (id) => document.getElementById(id);
let R = null;              // último resumen del sistema
let vista = null, seccion = "red", limpiar = () => {};

// Crea elementos sin interpretar HTML: los nombres de redes y discos vienen de fuera.
function h(etiqueta, atributos, ...hijos) {
  const e = document.createElement(etiqueta);
  for (const [k, v] of Object.entries(atributos || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k in e && k !== "list" && k !== "form") e[k] = v;
    else e.setAttribute(k, v);
  }
  e.append(...hijos.flat(9).filter((x) => x !== null && x !== undefined && x !== false));
  return e;
}
const pedir = async (ruta, cuerpo) => {
  const r = await fetch(ruta, cuerpo === undefined ? {} : {
    method: "POST", body: JSON.stringify(cuerpo),
    headers: { "Content-Type": "application/json", "X-OS-Ficha": FICHA },
  });
  if (r.status === 403) { location.reload(); }   // el panel se reinició y cambió la ficha
  const d = await r.json();
  if (!r.ok) throw new Error(d.error || "No se pudo completar.");
  return d;
};
const orden = async (nombre, datos) => (await pedir("/api/orden", { orden: nombre, datos: datos || {} })).ok;
const tamano = (b) => b >= 1e12 ? `${(b / 1e12).toLocaleString("es", { maximumFractionDigits: 1 })} TB`
  : b >= 1e9 ? `${(b / 1e9).toLocaleString("es", { maximumFractionDigits: b < 1e10 ? 1 : 0 })} GB` : `${Math.round(b / 1e6)} MB`;
const duracion = (b) => {                        // a unos 4,5 Mbps de video más audio
  const min = Math.floor(b / 34e6);
  return min >= 120 ? `${Math.floor(min / 60)} horas` : `${min} minutos`;
};

/** Ejecuta una acción con el botón apagado mientras dura y muestra el error al lado. */
function accion(boton, error, tarea, espera) {
  const texto = boton.textContent;
  boton.disabled = true; error.textContent = "";
  if (espera) boton.textContent = espera;
  return Promise.resolve().then(tarea).catch((e) => { error.textContent = e.message; })
    .finally(() => { boton.disabled = false; boton.textContent = texto; });
}

function dialogo(...contenido) {
  const d = $("dialogo");
  const formulario = h("form", { onsubmit: (e) => e.preventDefault() }, contenido);
  d.replaceChildren(formulario);
  if (!d.open) d.showModal();
  (formulario.querySelector("input") || formulario.querySelector("button")).focus();
  return d;
}
const cerrar = () => $("dialogo").close();
$("dialogo").addEventListener("cancel", (e) => { if ($("dialogo").dataset.fijo) e.preventDefault(); });

// ---------------------------------------------------------------- bloques compartidos
function bloqueWifi(alConectar) {
  const caja = h("div", { className: "bloque" }), error = h("p", { className: "error", role: "alert" });
  const lista = h("div", { className: "lista" });
  let vivo = true;
  const clave = (red) => {
    const nombre = red ? null : h("input", { maxLength: 32, required: true, autocomplete: "off" });
    const campo = h("input", { type: "password", maxLength: 64, autocomplete: "off" });
    const fallo = h("p", { className: "error", role: "alert" });
    const boton = h("button", { className: "encendida" }, "Conectar");
    const ver = h("input", { type: "checkbox", onchange: () => { campo.type = ver.checked ? "text" : "password"; } });
    const d = dialogo(h("h2", {}, red ? `Conectar a ${red.ssid}` : "Conectar a una red oculta"),
      nombre && h("label", { className: "campo" }, "Nombre de la red", nombre),
      (!red || red.seguridad) && h("label", { className: "campo" }, "Clave", campo),
      (!red || red.seguridad) && h("label", { className: "fila" }, ver, "Mostrar la clave"),
      fallo, h("div", { className: "fila" }, boton, h("button", { type: "button", onclick: cerrar }, "Cancelar")));
    d.querySelector("form").addEventListener("submit", () => accion(boton, fallo, async () => {
      await orden("wifi_conectar", red ? { hex: red.hex, clave: campo.value } : { ssid: nombre.value, clave: campo.value });
      cerrar(); await cargar("red"); if (alConectar) alConectar();
    }, "Conectando…"));
  };
  const cargar = async (cual) => {
    const d = await orden(cual);
    if (!vivo) return;
    lista.replaceChildren(...(d.redes.length ? d.redes.map((r) => h("div", { className: "fila" },
      h("div", { className: "crece" }, r.ssid || "Red sin nombre",
        h("small", {}, `${r.bandas.join(" y ")} · señal ${r.senal} %${r.seguridad ? "" : " · sin clave"}`)),
      r.en_uso ? h("span", { className: "lampara verde" }, h("i"), "Conectada")
        : h("button", { onclick: () => clave(r) }, "Conectar")))
      : [h("p", { className: "tenue" }, "No se ve ninguna red Wi-Fi. Acerca el equipo al router y busca otra vez.")]));
  };
  const buscar = h("button", { onclick: () => accion(buscar, error, () => cargar("wifi_buscar"), "Buscando…") }, "Buscar redes");
  caja.append(h("div", { className: "fila" }, h("h2", { className: "crece" }, "Wi-Fi"), buscar,
    h("button", { onclick: () => clave(null) }, "Red oculta")), error, lista);
  cargar("wifi_buscar").catch((e) => { error.textContent = e.message; });
  caja.soltar = () => { vivo = false; };
  return caja;
}

async function bloqueRed(alConectar) {
  const d = await orden("red"), caja = h("div", {});
  const cables = d.equipos.filter((e) => e.tipo === "ethernet");
  caja.append(h("div", { className: "bloque" }, h("h2", {}, "Cable de red (Ethernet)"),
    h("div", { className: "lista" }, cables.length ? cables.map((e) => h("div", { className: "fila" },
      h("div", { className: "crece" }, e.conectado && e.ip ? "Conectado" : e.estado === "unavailable" ? "Sin cable" : "Conectando o sin dirección",
        h("small", { className: "cifra" }, e.ip || e.nombre)),
      e.conexion && h("button", { onclick: () => ipFija(e) }, e.metodo === "manual" ? "Dirección fija" : "Dirección automática")))
      : h("p", { className: "tenue" }, "Este equipo no tiene conector de red.")),
    h("p", { className: "tenue" }, "El cable da la señal más estable. Los iPhones siguen por Wi-Fi conectados al mismo router.")));
  if (d.hay_wifi) { const w = bloqueWifi(alConectar); caja.append(w); caja.soltar = w.soltar; }
  else caja.append(h("p", { className: "nota" }, "No se detectó una tarjeta Wi-Fi. Puedes usar el cable de red."));
  return caja;
}
function ipFija(e) {
  const fallo = h("p", { className: "error", role: "alert" });
  const ip = h("input", { placeholder: "192.168.1.50/24", value: e.metodo === "manual" ? `${e.ip || ""}/24` : "" });
  const puerta = h("input", { placeholder: "192.168.1.1" });
  const enviar = (boton, datos) => accion(boton, fallo, async () => {
    await orden("ethernet", { equipo: e.nombre, ...datos }); cerrar(); abrir("ajustes", "red");
  }, "Aplicando…");
  const fija = h("button", { type: "button", onclick: () => enviar(fija, { metodo: "manual", ip: ip.value, puerta: puerta.value }) }, "Usar dirección fija");
  const auto = h("button", { type: "button", className: "encendida", onclick: () => enviar(auto, { metodo: "auto" }) }, "Automática (recomendado)");
  dialogo(h("h2", {}, "Dirección de este equipo"),
    h("p", { className: "tenue" }, "Una dirección fija evita volver a escanear los QR cuando se reinicia el router."),
    h("label", { className: "campo" }, "Dirección y máscara", ip), h("label", { className: "campo" }, "Puerta de enlace (router)", puerta),
    fallo, h("div", { className: "fila" }, auto, fija, h("button", { type: "button", onclick: cerrar }, "Cancelar")));
}

async function bloqueAudio() {
  const caja = h("div", {}), error = h("p", { className: "error", role: "alert" });
  const pintar = (d) => {
    const grupo = (titulo, nodos, salida) => h("div", { className: "bloque" }, h("h2", {}, titulo),
      h("div", { className: "lista" }, nodos.length ? nodos.map((n) => {
        const cifra = h("span", { className: "cifra" }, `${n.volumen} %`);
        return h("div", { className: "fila" },
          h("button", { "aria-pressed": String(n.elegido), onclick: (e) => accion(e.currentTarget, error, async () => pintar(await orden("audio_elegir", { id: n.id }))) }, n.elegido ? "En uso" : "Usar"),
          h("span", { className: "crece" }, n.nombre),
          h("input", { type: "range", min: 0, max: 100, value: n.volumen, className: "volumen", ariaLabel: `Volumen de ${n.nombre}`,
            oninput: (e) => { cifra.textContent = `${e.target.value} %`; },
            onchange: (e) => orden("audio_volumen", { id: n.id, volumen: Number(e.target.value) }).catch((x) => { error.textContent = x.message; }) }),
          cifra,
          h("button", { "aria-pressed": String(n.silencio), onclick: (e) => accion(e.currentTarget, error, async () => pintar(await orden("audio_silencio", { id: n.id, silencio: !n.silencio }))) }, n.silencio ? "Silenciado" : "Silenciar"),
          salida && h("button", { onclick: (e) => accion(e.currentTarget, error, () => orden("audio_probar", { id: n.id }), "Sonando…") }, "Probar"));
      }) : h("p", { className: "tenue" }, salida ? "No se detectó salida de sonido. Conecta unos audífonos o una interfaz USB."
        : "No se detectó micrófono. Puedes usar el audio de los iPhones.")));
    caja.replaceChildren(grupo("Escuchar por", d.salidas, true), grupo("Micrófonos y entradas", d.entradas, false), error);
  };
  pintar(await orden("audio"));
  return caja;
}

async function bloqueVideo(alCambiar) {
  const d = await orden("discos"), caja = h("div", { className: "bloque" }), error = h("p", { className: "error", role: "alert" });
  const elegir = (boton, datos) => accion(boton, error, async () => {
    await orden("video_elegir", datos); caja.replaceWith(await bloqueVideo(alCambiar)); if (alCambiar) alCambiar();
  }, "Preparando…");
  const fila = (activo, titulo, detalle, datos, interno) => {
    const boton = h("button", { "aria-pressed": String(activo) }, activo ? "En uso" : "Usar");
    boton.onclick = () => activo ? null : interno ? confirmarInterno(titulo, () => elegir(boton, { ...datos, acepto_interno: true })) : elegir(boton, datos);
    return h("div", { className: "fila" }, h("div", { className: "crece" }, titulo, h("small", {}, detalle)), boton);
  };
  const filas = [];
  for (const disco of d.discos) for (const p of disco.partes) if (p.sirve) {
    const activo = d.video.tipo === "disco" && d.video.id === p.id;
    filas.push([!disco.externo, fila(activo, p.etiqueta || disco.marca,
      `${disco.externo ? "Disco externo" : "Disco interno"} · ${disco.marca} · ${tamano(p.tamano)}${p.sistema ? ` · tiene ${p.sistema}` : ""}`
      + (p.fs === "vfat" ? " · corta los videos a los 4 GB" : ""), { tipo: "disco", id: p.id }, !disco.externo)]);
  }
  filas.sort((a, b) => a[0] - b[0]);
  if (d.persistencia) filas.unshift([0, fila(d.video.tipo === "persistente", d.persistencia === "usb" ? "Esta USB" : "Disco del sistema",
    d.video.tipo === "persistente" ? `Quedan ${tamano(d.video_libre)}, unas ${duracion(d.video_libre)} de video` : "Se conserva al apagar", { tipo: "persistente" })]);
  else filas.push([0, fila(d.video.tipo === "memoria", "Solo memoria, para probar",
    `Se pierde al apagar. Caben unos ${duracion(d.video.tipo === "memoria" ? d.video_libre : 5e8)}`, { tipo: "memoria" })]);
  caja.append(h("div", { className: "lista" }, filas.map((f) => f[1])), error);
  const usb = d.discos.find((x) => x.arranque);
  if (!d.persistencia && usb && usb.externo && !usb.solo_lectura) caja.append(h("div", { className: "nota fila" },
    h("p", { className: "crece" }, "Esta USB todavía no guarda nada: al apagar se pierden los ajustes. Puedes usar su espacio libre para conservarlos."),
    h("button", { onclick: guardarEnUsb }, "Guardar en esta USB")));
  return caja;
}
function confirmarInterno(nombre, seguir) {
  dialogo(h("h2", {}, "Es un disco interno"),
    h("p", {}, `Se creará la carpeta OS-Grabaciones en «${nombre}». Los demás archivos no se tocan, pero OS podrá escribir en ese disco mientras lo uses.`),
    h("div", { className: "fila" }, h("button", { type: "button", onclick: cerrar }, "Cancelar"),
      h("button", { type: "button", onclick: () => { cerrar(); seguir(); } }, "Grabar en este disco")));
}
function guardarEnUsb() {
  const campo = h("input", { autocomplete: "off" }), fallo = h("p", { className: "error", role: "alert" });
  const boton = h("button", { className: "encendida" }, "Crear espacio");
  dialogo(h("h2", {}, "Guardar en esta USB"),
    h("p", {}, "Se crea una partición en el espacio libre de la USB desde la que arrancaste. No se toca ningún otro disco. Después hay que reiniciar."),
    h("label", { className: "campo" }, "Escribe GUARDAR para confirmar", campo), fallo,
    h("div", { className: "fila" }, boton, h("button", { type: "button", onclick: cerrar }, "Cancelar")))
    .querySelector("form").addEventListener("submit", () => accion(boton, fallo, async () => {
      await orden("persistencia_crear", { confirmacion: campo.value });
      dialogo(h("h2", {}, "Espacio creado"), h("p", {}, "Reinicia para empezar a usarlo. Lo que ya configuraste se conserva."),
        h("div", { className: "fila" }, h("button", { type: "button", className: "encendida", onclick: () => energia("reiniciar") }, "Reiniciar ahora"),
          h("button", { type: "button", onclick: cerrar }, "Más tarde")));
    }, "Creando…"));
}

// ---------------------------------------------------------------- asistente inicial
const PASOS = ["Idioma", "Teclado", "Hora", "Red", "Sonido", "Grabación"];
async function asistente(n) {
  vista = "asistente"; limpiar(); limpiar = () => {};
  $("barra").hidden = true; $("consola").hidden = true; $("principal").hidden = false;
  const cuerpo = h("div", { className: "cuerpo" }), error = h("p", { className: "error", role: "alert" });
  const siguiente = h("button", { className: "encendida" }, n === 5 ? "Empezar a producir" : "Siguiente");
  const atras = h("button", { disabled: n === 0, onclick: () => ir(n - 1) }, "Atrás");
  let guardar = async () => {};
  const ir = async (m) => { await orden("asistente", { paso: m }); await asistente(m); };
  siguiente.onclick = () => accion(siguiente, error, async () => {
    // El paso se guarda antes: cambiar el teclado reinicia la pantalla y debe continuar en el siguiente
    if (n < 5) await orden("asistente", { paso: n + 1 });
    const reinicia = await guardar();
    if (reinicia) { siguiente.textContent = "Aplicando…"; return new Promise(() => {}); }
    if (n < 5) return asistente(n + 1);
    await orden("asistente", { terminado: true }); await actualizar(); abrir("consola");
  });
  const opciones = (dato, mapa, clave) => {
    let elegida = dato;
    const teclas = h("div", { className: "teclas" }, Object.entries(mapa).map(([k, t]) =>
      h("button", { "aria-pressed": String(k === dato), onclick: (e) => {
        elegida = k; for (const b of teclas.children) b.setAttribute("aria-pressed", String(b === e.currentTarget));
        siguiente.focus();
      } }, t)));
    guardar = async () => (await orden("ajustar", { [clave]: elegida })).reinicia_pantalla;
    return teclas;
  };
  const o = n < 3 ? await orden("opciones") : null;
  if (n === 0) cuerpo.append(h("h1", {}, "¿Qué español usas?"), h("p", { className: "tenue" }, "Define cómo se escriben fechas y números."), opciones(o.region, o.regiones, "region"));
  if (n === 1) cuerpo.append(h("h1", {}, "¿Cómo es tu teclado?"), h("p", { className: "tenue" }, "Si lo cambias, la pantalla parpadea un momento."), opciones(o.teclado, o.teclados, "teclado"),
    h("label", { className: "campo" }, "Prueba aquí la ñ, la @ y los acentos con el teclado actual", h("input", { autocomplete: "off" })));
  if (n === 2) {
    const zona = h("select", { size: 1, onchange: () => siguiente.focus() }, o.zonas.map((z) => h("option", { value: z, selected: z === o.zona }, z.replaceAll("_", " ").replaceAll("/", " › "))));
    guardar = async () => { await orden("ajustar", { zona: zona.value }); };
    cuerpo.append(h("h1", {}, "¿Dónde estás?"), h("p", { className: "tenue" }, "Las grabaciones llevan la fecha y hora de esta zona. Escribe el nombre de la ciudad para saltar a ella."), h("label", { className: "campo" }, "Zona horaria", zona));
  }
  if (n === 3) { const b = await bloqueRed(() => siguiente.focus()); cuerpo.append(h("h1", {}, "Conecta la red"), h("p", { className: "tenue" }, "Los iPhones llegan por aquí. Si no tienes red ahora, sigue: se puede mezclar y grabar igual."), b); limpiar = b.soltar || limpiar; }
  if (n === 4) cuerpo.append(h("h1", {}, "Prueba el sonido"), await bloqueAudio());
  if (n === 5) cuerpo.append(h("h1", {}, "¿Dónde guardas las grabaciones?"), await bloqueVideo(() => siguiente.focus()));
  cuerpo.append(error);
  $("principal").replaceChildren(h("div", { className: "asistente" },
    h("aside", {}, h("img", { src: "/marca.svg", alt: "OS" }), PASOS.map((p, i) => h("div", { className: `paso ${i === n ? "actual" : i < n ? "hecho" : ""}`, "aria-current": i === n ? "step" : null }, h("b", { className: "cifra" }, i + 1), p))),
    h("section", {}, cuerpo, h("div", { className: "pie" }, atras, siguiente))));
  siguiente.focus();
}

// ---------------------------------------------------------------- iPhones
let app = "larix";
const APPS = { larix: "Larix Broadcaster", moblin: "Moblin", srt: "Mavis u otra app" };
function iphones() {
  const caja = h("div", { className: "iphones" });
  if (!R.ip) {
    caja.append(h("div", { className: "bloque" }, h("h1", {}, "Conecta este equipo a la red"),
      h("p", {}, "Los iPhones envían el video por la red local. Conecta un cable o entra al mismo Wi-Fi que ellos."),
      h("div", {}, h("button", { className: "encendida", onclick: () => abrir("ajustes", "red") }, "Abrir ajustes de red"))));
    return caja;
  }
  const camaras = h("div", { className: "camaras" }, [1, 2, 3, 4].map((n) => h("article", { className: "camara", id: `camara${n}` },
    h("header", {}, h("h2", {}, `Cámara ${n}`), h("span", { className: "lampara" }, h("i"), h("span", {}, "Esperando"))),
    h("div", { className: "qr" }, h("img", { src: `/api/qr?app=${app}&camara=${n}&ip=${encodeURIComponent(R.ip)}`, alt: `Código QR de la cámara ${n}` })),
    h("code", {}, `srt://${R.ip}:${9000 + n}`))));
  caja.append(h("div", { className: "fila" }, h("h1", { className: "crece" }, "Escanea un código con cada iPhone"),
    Object.entries(APPS).map(([k, t]) => h("button", { "aria-pressed": String(k === app), onclick: () => { app = k; abrir("iphones"); } }, t))), camaras,
  app === "srt"
    ? h("p", { className: "tenue" }, `En tu app elige SRT, modo «caller», dirección ${R.ip}, el puerto de la cámara (9001 a 9004), 250 ms de latencia, H.264 a 1280×720 y 30 cuadros.`)
    : h("ol", { className: "pasos" }, [`Instala ${APPS[app]} en cada iPhone.`, "Conéctalo al mismo router que este equipo, en 5 GHz.",
      "Apunta al código con la cámara del iPhone y acepta la configuración.", "Pulsa transmitir. Usa un código distinto por iPhone."].map((t, i) => h("li", {}, h("b", {}, i + 1), t))));
  return caja;
}

// ---------------------------------------------------------------- ajustes
const SECCIONES = { red: "Red", sonido: "Sonido", pantallas: "Pantallas", discos: "Discos", region: "Idioma y hora", sistema: "Sistema", energia: "Reiniciar y apagar" };
const contenido = {
  red: async () => { const b = await bloqueRed(); limpiar = b.soltar || limpiar; return b; },
  sonido: bloqueAudio,
  pantallas: async () => {
    const d = await orden("pantallas"), error = h("p", { className: "error", role: "alert" });
    if (!d.pantallas.length) return h("p", { className: "nota" }, "No se pudo leer la pantalla conectada.");
    const cambiar = (nombre, datos) => orden("pantalla_cambiar", { nombre, ...datos }).then(() => abrir("ajustes", "pantallas")).catch((e) => { error.textContent = e.message; });
    return h("div", {}, d.pantallas.map((p) => h("div", { className: "bloque" }, h("h2", {}, p.marca),
      h("label", { className: "campo" }, "Resolución", h("select", { onchange: (e) => cambiar(p.nombre, { modo: e.target.value }) },
        p.modos.map((m) => h("option", { value: m.modo, selected: m.actual }, `${m.ancho} × ${m.alto} a ${m.hz} Hz`)))),
      h("div", {}, "Tamaño de la interfaz", h("div", { className: "fila" }, [1, 1.25, 1.5, 2].map((s) =>
        h("button", { "aria-pressed": String(Math.abs(p.escala - s) < 0.01), onclick: () => cambiar(p.nombre, { escala: s }) }, `${s * 100} %`)))))), error);
  },
  discos: async () => {
    const d = await orden("discos");
    return h("div", {}, h("div", { className: "bloque" }, h("h2", {}, "Dónde se graba"), await bloqueVideo()),
      h("div", { className: "bloque" }, h("h2", {}, "Discos conectados"), h("div", { className: "lista" }, d.discos.map((x) => fichaDisco(x))),
        h("p", { className: "tenue" }, "OS solo lee esta información. No escribe en un disco interno si no se lo pides.")));
  },
  region: async () => {
    const o = await orden("opciones"), error = h("p", { className: "error", role: "alert" });
    const campo = (titulo, clave, pares) => h("label", { className: "campo" }, titulo, h("select", { onchange: (e) => orden("ajustar", { [clave]: e.target.value }).catch((x) => { error.textContent = x.message; }) },
      pares.map(([k, t]) => h("option", { value: k, selected: k === o[clave] }, t))));
    return h("div", { className: "bloque" }, campo("Idioma y formatos", "region", Object.entries(o.regiones)), campo("Teclado (reinicia la pantalla)", "teclado", Object.entries(o.teclados)),
      campo("Zona horaria", "zona", o.zonas.map((z) => [z, z.replaceAll("_", " ").replaceAll("/", " › ")])), error);
  },
  sistema: async () => {
    const a = await orden("actualizacion"), c = R.codificador, error = h("p", { className: "error", role: "alert" });
    const actualizar = h("button", { onclick: () => accion(actualizar, error, async () => buscarActualizacion(), "Buscando…") }, "Buscar actualización en una memoria USB");
    const medida = c && (c.codificador === "vah264enc" ? `Aceleración de video funcionando (${c.fps_medidos.va720} cuadros por segundo medidos a 720p)`
      : `Sin aceleración de video: codifica el procesador (${Math.max(c.fps_medidos.x264_veryfast, c.fps_medidos.x264_ultrafast)} cuadros por segundo medidos a 720p)`);
    return h("div", {}, h("div", { className: "bloque" }, h("h2", {}, "Este equipo"), h("div", { className: "lista" },
      h("div", { className: "fila" }, h("span", { className: "crece" }, "Versión de OS"), h("span", { className: "cifra" }, a.version)),
      h("div", { className: "fila" }, h("div", { className: "crece" }, "Codificador", h("small", {}, medida || "Comprobando…")), h("span", { className: "cifra" }, c ? `${c.alto}p${c.fps} · ${c.kbps} kbps` : "")),
      h("div", { className: "fila" }, h("span", { className: "crece" }, "Procesador"), h("span", { className: "cifra" }, `${R.cpu} %${R.temperatura ? ` · ${R.temperatura} °C` : ""}`)))),
    h("div", { className: "bloque" }, h("h2", {}, "Actualizar"),
      h("p", { className: "tenue" }, a.actualizable ? "Copia en una memoria USB los tres archivos de la versión nueva (.iso, .manifiesto.json y .firma) y conéctala. Solo se instalan versiones firmadas, nunca durante una transmisión o grabación."
        : "Para actualizar desde aquí hace falta el sistema instalado en disco, o una USB de 16 GB o más con «Guardar en esta USB» activado. También puedes grabar otra vez la USB con la versión nueva."),
      h("div", { className: "fila" }, actualizar, a.anterior && h("button", { onclick: volverVersion }, `Volver a la versión ${a.anterior}`)), error),
    h("div", { className: "bloque" }, h("h2", {}, "Ayuda"), h("div", { className: "fila" },
      h("button", { onclick: reiniciarConsola }, "Reiniciar la consola"),
      h("button", { onclick: (e) => accion(e.currentTarget, error, async () => { const d = await orden("diagnostico"); dialogo(h("h2", {}, "Diagnóstico"), h("pre", { tabIndex: 0 }, d.texto), h("p", { className: "tenue" }, "No incluye claves ni direcciones de transmisión."), h("div", {}, h("button", { type: "button", onclick: cerrar }, "Cerrar"))); }, "Reuniendo…") }, "Ver diagnóstico"))),
    h("div", { className: "bloque" }, h("h2", {}, "Instalar en un disco"), h("p", { className: "tenue" }, "Borra un disco completo y deja OS instalado en él. No hace falta para usar OS desde la USB."),
      h("div", {}, h("button", { className: "peligro", onclick: () => abrir("instalar") }, "Instalar en un disco…"))));
  },
  energia: async () => h("div", { className: "bloque" }, h("p", { className: "tenue" }, "La consola cierra la grabación antes de apagarse."),
    h("div", { className: "fila" }, h("button", { onclick: () => energia("reiniciar") }, "Reiniciar"), h("button", { className: "peligro", onclick: () => energia("apagar") }, "Apagar"))),
};
function fichaDisco(d, extra) {
  return h("div", { className: "fila" }, h("div", { className: "crece" }, h("b", {}, d.marca), " ", h("span", { className: "cifra" }, tamano(d.tamano)),
    h("small", {}, `${d.arranque ? "USB de arranque" : d.externo ? "Externo" : "Interno"} · ${d.nombre}${d.serie ? ` · serie ${d.serie}` : ""}`),
    d.partes.length ? d.partes.map((p) => h("small", {}, `${tamano(p.tamano)} — ${p.sistema || p.contenido}${p.etiqueta ? ` «${p.etiqueta}»` : ""}`)) : h("small", {}, "Vacío, sin particiones")), extra);
}
function ajustes() {
  const hueco = h("section", {}, h("p", { className: "tenue" }, "Leyendo…"));
  const actual = seccion;
  contenido[actual]().then((c) => { if (vista === "ajustes" && seccion === actual) hueco.replaceChildren(h("h1", {}, SECCIONES[actual]), h("br"), c); })
    .catch((e) => hueco.replaceChildren(h("p", { className: "error", role: "alert" }, e.message)));
  return h("div", { className: "ajustes" }, h("nav", { ariaLabel: "Ajustes" }, Object.entries(SECCIONES).map(([k, t]) => h("button", { "aria-current": k === seccion ? "page" : null, onclick: () => abrir("ajustes", k) }, t))), hueco);
}

function energia(que) {
  const o = R.consola.ocupada, verbo = que === "apagar" ? "Apagar" : "Reiniciar", fallo = h("p", { className: "error", role: "alert" });
  const boton = h("button", { className: o === false ? "encendida" : "peligro" }, o === false ? verbo : `${verbo} de todos modos`);
  boton.onclick = () => accion(boton, fallo, async () => { await orden(que, { aunque_ocupada: o !== false }); return new Promise(() => {}); }, que === "apagar" ? "Apagando…" : "Reiniciando…");
  boton.type = "button";
  dialogo(h("h2", {}, `¿${verbo} el equipo?`), o && h("p", {}, "Hay una transmisión o grabación en curso y se va a cortar."),
    o === null && h("p", {}, "La consola no informa si está transmitiendo. Comprueba que terminaste antes de seguir."),
    fallo, h("div", { className: "fila" }, boton, h("button", { type: "button", onclick: cerrar }, "Cancelar")));
}
function reiniciarConsola() {
  const fallo = h("p", { className: "error", role: "alert" }), boton = h("button", { type: "button", className: "encendida" }, "Reiniciar la consola");
  boton.onclick = () => accion(boton, fallo, async () => { await orden("reiniciar_consola", { aunque_ocupada: true }); cerrar(); }, "Reiniciando…");
  dialogo(h("h2", {}, "¿Reiniciar la consola?"), h("p", {}, "Si hay una transmisión o grabación, se corta y vuelve en unos segundos."), fallo,
    h("div", { className: "fila" }, boton, h("button", { type: "button", onclick: cerrar }, "Cancelar")));
}

// ---------------------------------------------------------------- operaciones largas
async function seguirTarea(titulo, alTerminar) {
  const barra = h("progress", { max: 1 }), detalle = h("p", { className: "cifra tenue" }, "Preparando…");
  const d = dialogo(h("h2", {}, titulo), barra, detalle, h("p", { className: "tenue" }, "No apagues el equipo ni desconectes la memoria."), h("button", { type: "button", hidden: true }));
  d.dataset.fijo = "1";
  for (;;) {
    await new Promise((r) => setTimeout(r, 1000));
    let t; try { t = await orden("tarea"); } catch { continue; }
    if (t.total) { barra.value = t.hecho / t.total; detalle.textContent = `${Math.round(100 * t.hecho / t.total)} %`; }
    if (t.activa) continue;
    delete d.dataset.fijo;
    return t.error ? dialogo(h("h2", {}, "No se completó"), h("p", { className: "error", role: "alert" }, t.error), h("div", {}, h("button", { type: "button", onclick: cerrar }, "Cerrar"))) : alTerminar(t.resultado);
  }
}
const pedirReinicio = (titulo, texto) => dialogo(h("h2", {}, titulo), h("p", {}, texto), h("div", { className: "fila" },
  h("button", { type: "button", className: "encendida", onclick: () => energia("reiniciar") }, "Reiniciar"), h("button", { type: "button", onclick: cerrar }, "Más tarde")));
async function buscarActualizacion() {
  const d = await orden("actualizacion_buscar"), fallo = h("p", { className: "error", role: "alert" });
  dialogo(h("h2", {}, "Actualizaciones encontradas"), d.actuales.length ? h("div", { className: "lista" }, d.actuales.map((a) => h("div", { className: "fila" },
    h("div", { className: "crece" }, a.error ? a.archivo : `Versión ${a.version}`, h("small", {}, a.error || (!a.lista ? "Falta el archivo .iso junto a la firma." : a.nueva ? "Firma válida" : "No es más nueva que la instalada"))),
    !a.error && a.lista && a.nueva && h("button", { type: "button", className: "encendida", onclick: (e) => accion(e.currentTarget, fallo, async () => {
      await orden("actualizacion_instalar", { id: a.id, archivo: a.archivo });
      seguirTarea(`Instalando la versión ${a.version}`, (r) => pedirReinicio("Actualización lista", `La versión ${r.version} se usará al reiniciar. Si no arranca bien, OS vuelve solo a la actual.`));
    }) }, "Instalar")))) : h("p", {}, "No hay ninguna memoria externa con una actualización de OS."), fallo, h("div", {}, h("button", { type: "button", onclick: cerrar }, "Cerrar")));
}
function volverVersion() {
  const fallo = h("p", { className: "error", role: "alert" }), boton = h("button", { type: "button", className: "encendida" }, "Volver");
  boton.onclick = () => accion(boton, fallo, async () => { const r = await orden("actualizacion_volver"); r.reiniciar ? pedirReinicio("Listo", "La versión anterior se usará al reiniciar.") : cerrar(); });
  dialogo(h("h2", {}, "¿Volver a la versión anterior?"), h("p", {}, "Tus ajustes y grabaciones se conservan."), fallo, h("div", { className: "fila" }, boton, h("button", { type: "button", onclick: cerrar }, "Cancelar")));
}

function instalar() {
  const caja = h("div", { className: "cuerpo" });
  const salir = () => { orden("instalar_cancelar").catch(() => {}); abrir("ajustes", "sistema"); };
  const elegir = async () => {
    const d = await orden("instalar_discos"), error = h("p", { className: "error", role: "alert" });
    caja.replaceChildren(h("h1", {}, "¿En qué disco instalar OS?"), h("p", {}, "El disco elegido se borra completo, con todos sus sistemas y archivos. Todavía no se ha cambiado nada."),
      h("div", { className: "lista" }, d.discos.map((x) => fichaDisco(x, x.impedimento ? h("small", {}, x.impedimento) : h("button", { onclick: (e) => accion(e.currentTarget, error, async () => primera(await orden("instalar_preparar", { path: x.path }))) }, "Elegir")))),
      error, h("div", {}, h("button", { onclick: salir }, "Cancelar")));
  };
  const paso = (titulo, disco, etiqueta, esperado, boton, seguir) => {
    const campo = h("input", { autocomplete: "off", spellcheck: false }), error = h("p", { className: "error", role: "alert" });
    const tecla = h("button", { className: "peligro", disabled: true }, boton);
    campo.oninput = () => { tecla.disabled = campo.value.trim().toUpperCase() !== esperado; };
    caja.replaceChildren(h("form", { className: "bloque", onsubmit: (e) => { e.preventDefault(); if (!tecla.disabled) accion(tecla, error, () => seguir(campo.value.trim().toUpperCase())); } },
      h("h1", {}, titulo), h("div", { className: "lista" }, fichaDisco(disco)), h("label", { className: "campo" }, etiqueta, campo), error,
      h("div", { className: "fila" }, h("button", { type: "button", onclick: salir }, "Cancelar"), tecla)));
    campo.focus();
  };
  const primera = (p) => paso("Se borrará todo lo que hay en este disco", p.disco, `Primera confirmación: escribe ${p.frase1}`, p.frase1, "Continuar", (c1) =>
    paso("Última confirmación", p.disco, `Escribe el nombre del disco: ${p.frase2}`, p.frase2, "Borrar el disco e instalar", async (c2) => {
      await orden("instalar_ejecutar", { permiso: p.permiso, confirmacion1: c1, confirmacion2: c2 });
      seguirTarea("Instalando OS en el disco", () => dialogo(h("h2", {}, "OS está instalado"), h("p", {}, "Apaga el equipo, retira la USB y vuelve a encender."),
        h("div", { className: "fila" }, h("button", { type: "button", className: "encendida", onclick: () => energia("apagar") }, "Apagar"), h("button", { type: "button", onclick: () => { cerrar(); salir(); } }, "Seguir usando la USB"))));
    }));
  elegir().catch((e) => caja.replaceChildren(h("p", { className: "error" }, e.message), h("button", { onclick: salir }, "Volver")));
  return caja;
}

// ---------------------------------------------------------------- marco general
const VISTAS = { consola: "Consola", iphones: "iPhones", ajustes: "Ajustes" };
let marco = null, consolaViva = false;
function abrir(v, s) {
  limpiar(); limpiar = () => {};
  vista = v; if (s) seccion = s;
  $("barra").hidden = false;
  $("vistas").replaceChildren(...Object.entries(VISTAS).map(([k, t]) => h("button", { "aria-current": k === v || (v === "instalar" && k === "ajustes") ? "page" : null, onclick: () => abrir(k) }, t)));
  // La consola nunca se descarga al cambiar de vista: solo se oculta
  $("consola").hidden = v !== "consola"; $("principal").hidden = v === "consola";
  $("principal").replaceChildren(...(v === "iphones" ? [iphones()] : v === "ajustes" ? [ajustes()] : v === "instalar" ? [instalar()] : []));
  pintar();
}
function pintarConsola() {
  const viva = R.consola.responde;
  if (viva && !consolaViva) {
    marco = h("iframe", { src: "http://127.0.0.1:8800/", title: "Consola de producción", allow: "autoplay; fullscreen; microphone; camera" });
    $("consola").replaceChildren(marco); consolaViva = true;
    if (vista === "consola") marco.focus();
  } else if (!viva) {
    consolaViva = false;
    if (!$("consola").querySelector(".espera")) $("consola").append(h("div", { className: "espera" }, h("img", { src: "/marca.svg", alt: "" }), h("h2", {}, "Abriendo la consola…"), h("p", { className: "tenue" }, "Si tarda más de un minuto, reiníciala desde Ajustes › Sistema.")));
  }
}
function pintar() {
  if (!R || vista === "asistente") { $("avisos").replaceChildren(); return; }
  const lampara = (texto, color) => h("span", { className: `lampara ${color || ""}` }, h("i"), texto);
  const aire = R.consola.transmitiendo, graba = R.consola.grabando;
  $("lamparas").replaceChildren(...R.camaras.map((c, i) => lampara(`Cám ${i + 1}`, c ? "verde" : "")), lampara("Red", R.ip ? "verde" : "ambar"),
    lampara("Graba", graba ? "rojo" : ""), lampara("Al aire", aire ? "rojo" : ""));
  $("hora").textContent = R.hora;
  const a = R.avisos[0], caja = $("avisos");
  caja.className = a ? a.nivel : "";
  const firma = JSON.stringify([a, R.avisos.length]);
  if (caja.dataset.firma !== firma) {
    caja.dataset.firma = firma;
    caja.replaceChildren(...(a ? [h("b", {}, a.titulo), h("span", { title: a.texto }, a.texto),
      R.avisos.length > 1 && h("button", { onclick: verAvisos }, `Ver los ${R.avisos.length} avisos`),
      R.avisos.length === 1 && a.ir && h("button", { onclick: () => irA(a.ir) }, "Resolver")].filter(Boolean) : []));
  }
  R.camaras.forEach((viva, i) => {
    const c = $(`camara${i + 1}`); if (!c) return;
    c.classList.toggle("viva", viva);
    const l = c.querySelector(".lampara"); l.classList.toggle("verde", viva); l.lastChild.textContent = viva ? "Recibiendo" : "Esperando";
  });
  pintarConsola();
}
const irA = (d) => d === "iphones" ? abrir("iphones") : abrir("ajustes", d);
function verAvisos() {
  dialogo(h("h2", {}, "Avisos"), h("div", { className: "lista" }, R.avisos.map((a) => h("div", { className: "fila" }, h("span", { className: `lampara ${a.nivel}` }, h("i")),
    h("div", { className: "crece" }, h("b", {}, a.titulo), h("small", {}, a.texto)), a.ir && h("button", { type: "button", onclick: () => { cerrar(); irA(a.ir); } }, "Resolver")))),
  h("div", {}, h("button", { type: "button", onclick: cerrar }, "Cerrar")));
}
let ipAnterior;
async function actualizar() { R = await pedir("/api/resumen"); }
async function ciclo() {
  try {
    await actualizar();
    if (vista === null) R.asistente ? abrir("consola") : await asistente(R.paso);
    else if (vista === "iphones" && ipAnterior !== R.ip) abrir("iphones");
    ipAnterior = R.ip;
    pintar();
    await new Promise(requestAnimationFrame);   // solo late si la pantalla sigue presentando cuadros
    await pedir("/api/latido", {});
  } catch { /* el panel se está reiniciando: se vuelve a intentar */ }
  setTimeout(ciclo, 2500);
}
addEventListener("contextmenu", (e) => { if (!e.target.closest("input, pre, code")) e.preventDefault(); });
addEventListener("dragover", (e) => e.preventDefault());
addEventListener("drop", (e) => e.preventDefault());
ciclo();
