"use strict";
const $ = (id) => document.getElementById(id);

/** Crea un elemento. El texto siempre entra como texto, nunca como HTML. */
function el(etiqueta, props = {}, ...hijos) {
  const n = document.createElement(etiqueta);
  for (const [k, v] of Object.entries(props)) {
    if (k in n) n[k] = v; else n.setAttribute(k, v);
  }
  n.append(...hijos.filter((h) => h != null));
  return n;
}

async function api(ruta, opciones = {}) {
  const { json, ...resto } = opciones;
  if (json) Object.assign(resto, { method: "POST", body: JSON.stringify(json), headers: { "Content-Type": "application/json" } });
  let r;
  try { r = await fetch(ruta, resto); } catch { throw new Error("No pude conectar con el servidor local. ¿Sigue encendido?"); }
  if (!r.ok) {
    const cuerpo = await r.json().catch(() => ({}));
    throw new Error(typeof cuerpo.detail === "string" ? cuerpo.detail : "El servidor no aceptó la petición.");
  }
  return r;
}

/* ---------- Avatar ---------- */
const REPOSO = "En su rama, escuchando";
let regreso;
function animar(estado, texto, duracion) {
  clearTimeout(regreso);
  $("buho").dataset.estado = estado;
  $("estado").textContent = texto;
  if (duracion) regreso = setTimeout(() => animar("reposo", REPOSO), duracion);
}

/* ---------- Ajustes: { recordar, activo, claves: { id: { clave, modelos, modelo } } } ---------- */
const GUARDADO = "olmo-ajustes";
let ajustes = { recordar: false, activo: null, claves: {} };
try { ajustes = JSON.parse(localStorage.getItem(GUARDADO) ?? sessionStorage.getItem(GUARDADO)) ?? ajustes; } catch { /* dato dañado: se empieza de cero */ }
let proveedores = [];

function guardarAjustes() {
  const [usar, limpiar] = ajustes.recordar ? [localStorage, sessionStorage] : [sessionStorage, localStorage];
  limpiar.removeItem(GUARDADO);
  usar.setItem(GUARDADO, JSON.stringify(ajustes));
  const nombre = proveedores.find((p) => p.id === ajustes.activo)?.nombre;
  $("abrir-ajustes").textContent = nombre ? `${nombre} · ${ajustes.claves[ajustes.activo].modelo}` : "Conectar un modelo";
}

function filaProveedor(p) {
  const datos = ajustes.claves[p.id];
  const caja = el("div", { className: "proveedor" });
  const aviso = el("p", { className: "aviso", role: "alert" });
  const refrescar = () => { guardarAjustes(); pintarProveedores(); };
  caja.append(el("div", { className: "titulo-proveedor" }, el("h3", {}, p.nombre),
    datos ? null : el("a", { href: p.url_claves, target: "_blank", rel: "noreferrer" }, "Obtener una clave")));

  if (datos) {
    const selector = el("select", {}, ...datos.modelos.map((m) => el("option", { value: m }, m)));
    selector.value = datos.modelo;
    selector.onchange = () => { datos.modelo = selector.value; ajustes.activo = p.id; refrescar(); };
    const activo = ajustes.activo === p.id;
    caja.append(el("div", { className: "fila" },
      el("label", {}, el("span", { className: "oculto" }, `Modelo de ${p.nombre}`), selector),
      el("button", { type: "button", disabled: activo, onclick: () => { ajustes.activo = p.id; refrescar(); } }, activo ? "En uso" : "Usar"),
      el("button", { type: "button", onclick: () => {
        delete ajustes.claves[p.id];
        if (activo) ajustes.activo = Object.keys(ajustes.claves)[0] ?? null;
        refrescar();
      } }, "Quitar")));
    return caja;
  }

  const campo = el("input", { type: "password", placeholder: "API key", autocomplete: "off", spellcheck: false });
  const boton = el("button", { type: "button" }, "Conectar");
  const conectar = async () => {
    const clave = campo.value.trim();
    if (!clave) { aviso.textContent = "Pega primero la clave."; campo.focus(); return; }
    // Las cabeceras HTTP solo admiten estos caracteres; así se detecta un pegado con basura.
    if (!/^[\x21-\x7e]+$/.test(clave)) { aviso.textContent = "La clave contiene espacios o caracteres no válidos. Cópiala de nuevo."; return; }
    boton.disabled = true; boton.textContent = "Comprobando…"; aviso.textContent = "";
    try {
      const { modelos, preferido } = await (await api(`/api/proveedores/${p.id}/modelos`, { method: "POST", headers: { "X-Api-Key": clave } })).json();
      ajustes.claves[p.id] = { clave, modelos, modelo: preferido };
      ajustes.activo = p.id;
      refrescar();
    } catch (e) {
      aviso.textContent = e.message; boton.disabled = false; boton.textContent = "Conectar";
    }
  };
  boton.onclick = conectar;
  campo.onkeydown = (e) => { if (e.key === "Enter") { e.preventDefault(); conectar(); } };
  caja.append(el("div", { className: "fila" }, el("label", {}, el("span", { className: "oculto" }, `API key de ${p.nombre}`), campo), boton), aviso);
  return caja;
}
function pintarProveedores() {
  // Conserva lo escrito en otros campos al repintar.
  const filas = proveedores.map((p) => { const f = filaProveedor(p); f.dataset.id = p.id; return f; });
  for (const vieja of $("proveedores").children) {
    const texto = vieja.querySelector("input")?.value;
    const nueva = filas.find((f) => f.dataset.id === vieja.dataset.id)?.querySelector("input");
    if (texto && nueva) nueva.value = texto;
  }
  $("proveedores").replaceChildren(...filas);
}

/* ---------- Cuaderno de gustos ---------- */
let perfil = { me_gusta: [], no_me_gusta: [], contexto: [], valoraciones: {} };
function pintarPerfil(nuevo) {
  perfil = nuevo;
  const valoradas = (v) => Object.entries(perfil.valoraciones).filter(([, o]) => o.valor === v).map(([id, o]) => [id, o.titulo]);
  const simples = (l) => perfil[l].map((v) => [v, v]);
  const grupos = [
    ["Te gusta", "me_gusta", simples("me_gusta")], ["Prefieres evitar", "no_me_gusta", simples("no_me_gusta")],
    ["Ten en cuenta", "contexto", simples("contexto")], ["Pendientes", "valoraciones", valoradas("interesa")],
    ["Ya lo conoces", "valoraciones", valoradas("visto")], ["Descartado", "valoraciones", valoradas("no")],
  ].filter(([, , valores]) => valores.length);
  document.querySelector(".cuaderno").classList.toggle("vacio", !grupos.length);
  $("cuaderno").replaceChildren(...(grupos.length ? grupos.flatMap(([titulo, lista, valores]) => [
    el("h3", {}, titulo),
    el("ul", {}, ...valores.map(([valor, texto]) => el("li", {}, texto, el("button", {
      type: "button", "aria-label": `Olvidar ${texto}`, title: "Olvidar",
      onclick: async () => { try { pintarPerfil(await (await api("/api/perfil/quitar", { json: { lista, valor } })).json()); } catch (e) { avisar(e.message); } },
    }, "×")))),
  ]) : [el("p", {}, "Todavía nada. Irá tomando notas mientras conversan, y podrás borrarlas.")]));
  for (const b of document.querySelectorAll(".opinion button")) {
    b.setAttribute("aria-pressed", perfil.valoraciones[b.dataset.id]?.valor === b.dataset.valor);
  }
}

/* ---------- Mensajes ---------- */
function enLinea(texto) {
  return texto.split(/(\*\*[^*]+\*\*|\*[^*\s][^*]*\*)/).map((t) =>
    /^\*\*.+\*\*$/s.test(t) ? el("strong", {}, t.slice(2, -2)) : /^\*.+\*$/s.test(t) ? el("em", {}, t.slice(1, -1)) : t);
}
/** Markdown mínimo: párrafos, listas, negrita y cursiva. */
function markdown(texto) {
  const bloques = [];
  let lista = null, parrafo = null;
  for (const linea of texto.split("\n")) {
    const item = linea.match(/^\s*(?:([-*•])|\d+[.)])\s+(.*)/);
    if (item) {
      const tipo = item[1] ? "UL" : "OL";
      if (lista?.tagName !== tipo) bloques.push(lista = el(tipo));
      lista.append(el("li", {}, ...enLinea(item[2]))); parrafo = null;
    } else if (!linea.trim()) { parrafo = null; } else {
      const limpio = linea.replace(/^#+\s+/, "");
      if (parrafo) parrafo.append(el("br"), ...enLinea(limpio)); else bloques.push(parrafo = el("p", {}, ...enLinea(limpio)));
      lista = null;
    }
  }
  return bloques;
}

const TIPOS = { pelicula: "Película", serie: "Serie", libro: "Libro", juego: "Juego" };
function tarjeta(t) {
  const imagen = t.imagen && el("img", { src: t.imagen, alt: "", referrerPolicy: "no-referrer", onerror: (e) => e.target.remove() });
  const opiniones = [["interesa", "Me interesa"], ["visto", "Ya lo conozco"], ["no", "No es para mí"]];
  return el("article", { className: "tarjeta" },
    el("div", { className: `portada ${t.tipo}` }, TIPOS[t.tipo], imagen),
    el("div", { className: "cuerpo-tarjeta" },
      el("p", { className: "papel" }, t.papel),
      el("h3", {}, el("a", { href: t.url, target: "_blank", rel: "noreferrer" }, t.titulo)),
      el("p", { className: "datos" }, [TIPOS[t.tipo], t.anio, t.autor, t.puntuacion, t.detalle].filter(Boolean).join(" · ")),
      el("p", { className: "por-que" }, t.por_que),
      el("p", { className: "ojo" }, el("strong", {}, "Ojo: "), t.ojo),
      el("div", { className: "opinion" }, ...opiniones.map(([valor, texto]) => {
        const b = el("button", { type: "button", "aria-pressed": perfil.valoraciones[t.id]?.valor === valor }, texto);
        Object.assign(b.dataset, { id: t.id, valor });
        b.onclick = async () => {
          const quitar = b.getAttribute("aria-pressed") === "true";
          try {
            pintarPerfil(await (await (quitar
              ? api("/api/perfil/quitar", { json: { lista: "valoraciones", valor: t.id } })
              : api("/api/perfil/valoraciones", { json: { id: t.id, titulo: t.titulo, tipo: t.tipo, valor } }))).json());
            if (!ocupado) animar("contento", "Tomando nota", 1600);
          } catch (e) { avisar(e.message); }
        };
        return b;
      }))));
}

const abajo = () => { $("charla").scrollTop = $("charla").scrollHeight; };
function agregar(nodo) {
  const c = $("charla"), pegado = c.scrollHeight - c.scrollTop - c.clientHeight < 120;
  $("mensajes").append(nodo);
  if (pegado) abajo();
  return nodo;
}
const avisar = (texto) => agregar(el("p", { className: "aviso", role: "alert" }, texto));
const agregarTarjetas = (ts) => agregar(el("div", { className: "tarjetas" }, ...ts.map(tarjeta)));

const IDEAS = [
  "Tengo dos horas esta noche y quiero una película que me sorprenda",
  "Terminé Severance y me dejó un vacío. ¿Qué sigue?",
  "Quiero volver a leer, pero me cuesta concentrarme",
  "Un juego corto para desconectar del trabajo",
];
function bienvenida() {
  $("mensajes").replaceChildren(el("div", { className: "bienvenida" },
    el("h2", {}, "¿Qué te apetece ver, leer o jugar?"),
    el("p", {}, "Soy Olmo. Cuéntame cómo estás, cuánto tiempo tienes o qué te gustó últimamente, y te daré pocas opciones, bien elegidas."),
    el("div", { className: "ideas" }, ...IDEAS.map((i) => el("button", { type: "button", onclick: () => enviar(i) }, i)))));
}

/* ---------- Conversación ---------- */
const nuevoHilo = () => { const h = crypto.randomUUID(); localStorage.setItem("olmo-hilo", h); return h; };
let hilo = localStorage.getItem("olmo-hilo") ?? nuevoHilo();
let ocupado = null; // AbortController del turno en curso

function marcarOcupado(control) {
  ocupado = control;
  $("enviar").textContent = control ? "Detener" : "Enviar";
}

async function* leerEventos(respuesta) {
  const lector = respuesta.body.pipeThrough(new TextDecoderStream()).getReader();
  let resto = "";
  for (;;) {
    const { value, done } = await lector.read();
    if (done) return;
    const partes = (resto + value).split("\n\n");
    resto = partes.pop();
    for (const p of partes) if (p.startsWith("data: ")) yield JSON.parse(p.slice(6));
  }
}

async function enviar(texto) {
  texto = texto.trim();
  if (!texto || ocupado) return;
  const activo = ajustes.claves[ajustes.activo];
  if (!activo) { $("entrada").value = texto; $("ajustes").showModal(); return; }

  document.querySelector(".bienvenida")?.remove();
  $("entrada").value = ""; ajustarAltura();
  agregar(el("div", { className: "persona" }, texto)); abajo();
  const control = new AbortController();
  marcarOcupado(control);
  animar("pensando", "Pensando…");

  let burbuja = null, acumulado = "", terminado = false;
  try {
    const r = await api("/api/chat", {
      method: "POST", signal: control.signal,
      headers: { "Content-Type": "application/json", "X-Api-Key": activo.clave },
      body: JSON.stringify({ hilo, mensaje: texto, proveedor: ajustes.activo, modelo: activo.modelo }),
    });
    for await (const e of leerEventos(r)) {
      if (e.tipo === "texto") {
        burbuja ??= agregar(el("div", { className: "olmo" }));
        acumulado += e.texto;
        const c = $("charla"), pegado = c.scrollHeight - c.scrollTop - c.clientHeight < 120;
        burbuja.replaceChildren(...markdown(acumulado));
        if (pegado) abajo();
        animar("hablando", "Hablando");
      } else if (e.tipo === "parrafo") { burbuja = null; acumulado = ""; }
      else if (e.tipo === "buscando") animar("buscando", `Buscando ${e.consultas.join(", ")}`);
      else if (e.tipo === "perfil") pintarPerfil(e.perfil);
      else if (e.tipo === "tarjetas") { agregarTarjetas(e.tarjetas); burbuja = null; acumulado = ""; animar("contento", "Encontró algo para ti"); }
      else if (e.tipo === "error") { terminado = true; avisar(e.mensaje); animar("apenado", "Algo salió mal", 5000); }
      else if (e.tipo === "fin") { terminado = true; animar("reposo", REPOSO); }
    }
    if (!terminado) throw new Error("La respuesta se cortó antes de terminar. Inténtalo de nuevo.");
  } catch (e) {
    if (control.signal.aborted) animar("reposo", REPOSO);
    else { avisar(e.message); animar("apenado", "Algo salió mal", 5000); }
  } finally {
    if (ocupado === control) marcarOcupado(null);
  }
}

function ajustarAltura() {
  const t = $("entrada");
  t.style.height = "auto"; t.style.height = `${t.scrollHeight}px`;
}

$("formulario").onsubmit = (e) => { e.preventDefault(); if (ocupado) ocupado.abort(); else enviar($("entrada").value); };
$("entrada").oninput = ajustarAltura;
$("entrada").onkeydown = (e) => {
  if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); enviar(e.target.value); }
};
$("nueva").onclick = () => { ocupado?.abort(); hilo = nuevoHilo(); bienvenida(); $("entrada").focus(); };
$("abrir-ajustes").onclick = () => $("ajustes").showModal();
$("cerrar-ajustes").onclick = () => $("ajustes").close();
$("recordar").onchange = (e) => { ajustes.recordar = e.target.checked; guardarAjustes(); };

(async function iniciar() {
  $("recordar").checked = ajustes.recordar;
  bienvenida();
  try {
    proveedores = await (await api("/api/proveedores")).json();
    guardarAjustes(); pintarProveedores();
    pintarPerfil(await (await api("/api/perfil")).json());
    const previos = await (await api(`/api/hilos/${hilo}`)).json();
    if (previos.length && !ocupado) {
      $("mensajes").replaceChildren();
      for (const m of previos) {
        if (m.rol === "tarjetas") agregarTarjetas(m.tarjetas);
        else if (m.rol === "olmo") agregar(el("div", { className: "olmo" }, ...markdown(m.texto)));
        else agregar(el("div", { className: "persona" }, m.texto));
      }
      abajo();
    }
  } catch (e) { avisar(e.message); }
})();
