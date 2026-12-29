// Recorre el asistente y todas las pantallas a 1366x768 y 1920x1080, con capturas en capturas/interfaz.
import { chromium } from "playwright";
import { spawn } from "node:child_process";
import { mkdirSync } from "node:fs";
import assert from "node:assert/strict";
const aqui = new URL(".", import.meta.url).pathname, SALIDA = `${aqui}../../capturas/interfaz`;
mkdirSync(SALIDA, { recursive: true });
const dormir = (ms) => new Promise((r) => setTimeout(r, ms));
const navegador = await chromium.launch({ executablePath: process.env.NAVEGADOR || undefined, args: ["--disable-dev-shm-usage"] });
let fallos = 0;
for (const [ancho, alto] of [[1366, 768], [1920, 1080]]) {
  const sim = spawn("python3", [`${aqui}simulador.py`], { stdio: ["pipe", "inherit", "inherit"] });
  for (let i = 0; i < 50; i++) { try { await fetch("http://127.0.0.1:8801/salud"); break; } catch { await dormir(200); } }
  const p = await navegador.newPage({ viewport: { width: ancho, height: alto } }), errores = [];
  p.on("pageerror", (e) => errores.push(e.message));
  p.on("console", (m) => m.type() === "error" && !/409|Failed to load/.test(m.text()) && errores.push(m.text()));
  const foto = async (n) => {
    await p.screenshot({ path: `${SALIDA}/${ancho}-${n}.png` });
    // Nada puede salirse de la pantalla a lo ancho ni taparse los botones
    const fuera = await p.evaluate(() => [...document.querySelectorAll("button,input,select,h1,h2,.lampara")].filter((e) => {
      const r = e.getBoundingClientRect(); return r.width && (r.right > innerWidth + 1 || r.left < -1);
    }).map((e) => e.textContent || e.tagName));
    assert.deepEqual(fuera, [], `se sale en ${n}`);
    const cortados = await p.evaluate(() => [...document.querySelectorAll("button")].filter((e) => e.scrollWidth > e.clientWidth + 2).map((e) => e.textContent));
    assert.deepEqual(cortados, [], `texto cortado en ${n}`);
  };
  const boton = (t) => p.getByRole("button", { name: t, exact: true });
  const paso = async (nombre, f) => { try { await f(); console.log(`ok    ${ancho}  ${nombre}`); } catch (e) { fallos++; console.log(`FALLA ${ancho}  ${nombre}: ${e.message.split("\n").slice(0, 8).join(" | ")}`); await p.screenshot({ path: `${SALIDA}/${ancho}-falla-${fallos}.png` }); } };
  p.setDefaultTimeout(6000);
  await p.goto("http://127.0.0.1:8801/");
  await paso("asistente solo con Enter, idioma a sonido", async () => {
    for (const [i, t] of ["¿Qué español usas?", "¿Cómo es tu teclado?", "¿Dónde estás?", "Conecta la red", "Prueba el sonido"].entries()) {
      await p.getByRole("heading", { name: t }).waitFor(); await dormir(250); await foto(`1${i}-asistente`);
      if (i === 3) {
        await boton("Conectar").first().click(); await p.getByLabel("Clave", { exact: true }).fill("incorrecta");
        await p.keyboard.press("Enter"); await p.getByText("La clave no es correcta.").waitFor(); await foto("13b-clave-mala");
        await p.getByLabel("Clave", { exact: true }).fill("correcta1"); await p.keyboard.press("Enter"); await p.getByText("Conectada").waitFor();
        assert.equal(await p.locator("b", { hasText: "Vecino" }).count(), 0, "el nombre de la red se interpretó como HTML");
        await boton("Siguiente").focus();
      }
      await p.keyboard.press("Enter");
    }
  });
  await paso("elegir disco externo y terminar", async () => {
    await p.getByRole("heading", { name: "¿Dónde guardas las grabaciones?" }).waitFor(); await foto("15-asistente");
    await p.locator(".fila", { hasText: "GRABACIONES" }).getByRole("button").click(); await p.locator(".fila", { hasText: "GRABACIONES" }).getByText("En uso").waitFor();
    await boton("Empezar a producir").click(); await p.frameLocator("iframe").getByRole("heading", { name: "Consola de prueba" }).waitFor(); await dormir(300); await foto("20-consola");
  });
  await paso("la consola no se recarga al cambiar de vista", async () => {
    const m = p.frames().find((f) => f.url().includes(":8800")); await m.evaluate(() => { window.marca = 7; });
    await boton("iPhones").click(); await p.locator("#camara1.viva").waitFor(); await p.waitForFunction(() => [...document.querySelectorAll(".qr img")].every((i) => i.naturalWidth > 0)); await foto("30-iphones");
    await boton("Moblin").click(); await dormir(300); await foto("31-moblin");
    await boton("Consola").click(); assert.equal(await m.evaluate(() => window.marca), 7);
  });
  for (const [s, t] of [["red", "Red"], ["sonido", "Sonido"], ["pantallas", "Pantallas"], ["discos", "Discos"], ["region", "Idioma y hora"], ["sistema", "Sistema"], ["energia", "Reiniciar y apagar"]])
    await paso(`ajustes: ${t}`, async () => { await boton("Ajustes").click(); await boton(t).click(); await p.getByRole("heading", { name: t, level: 1 }).waitFor(); await dormir(200); await foto(`40-${s}`); });
  await paso("disco interno pide confirmación", async () => {
    await boton("Discos").click(); await p.locator(".fila", { hasText: "Disco interno · ATA" }).getByRole("button").click();
    await p.getByText("Es un disco interno").waitFor(); await foto("50-interno"); await boton("Cancelar").click();
  });
  await paso("instalación: dos confirmaciones escritas", async () => {
    await boton("Sistema").click(); await boton("Instalar en un disco…").click(); await p.getByText("Linux Mint 22").waitFor(); await foto("60-instalar");
    await boton("Elegir").click(); await p.getByText("Primera confirmación").waitFor(); assert(await boton("Continuar").isDisabled());
    await p.locator("input").fill("BORRA"); assert(await boton("Continuar").isDisabled()); await p.locator("input").fill("BORRAR"); await foto("61-confirmar"); await p.keyboard.press("Enter");
    await p.getByRole("heading", { name: "Última confirmación" }).waitFor(); assert(await boton("Borrar el disco e instalar").isDisabled()); await foto("62-confirmar");
    await p.locator("input").fill("ATA WDC WD10EZEX"); await boton("Borrar el disco e instalar").click(); await p.locator("progress").waitFor(); await foto("63-avance");
    await p.keyboard.press("Escape"); assert(await p.locator("progress").isVisible(), "Escape no debe cerrar el avance");
    await p.getByText("OS está instalado").waitFor(); await boton("Seguir usando la USB").click();
  });
  await paso("sin errores de JavaScript", async () => assert.deepEqual(errores, []));
  await p.close(); const fin = new Promise((r) => sim.on("exit", r)); sim.stdin.end(); await fin;
}
await navegador.close();
process.exit(fallos ? 1 : 0);
