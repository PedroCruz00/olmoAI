"""Servidor local: sirve la interfaz y transmite las respuestas del agente por SSE."""

import json
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from langchain_core.messages import AIMessageChunk, HumanMessage, ToolMessage
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.errors import GraphRecursionError
from langgraph.store.sqlite.aio import AsyncSqliteStore
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app import perfil, proveedores
from app.agente import LIMITE_PASOS, Contexto, crear_grafo

RAIZ = Path(__file__).parent
DATOS = Path(os.getenv("DATOS", RAIZ.parent / "datos"))
log = logging.getLogger("olmo")

NombreProveedor = Literal["anthropic", "openai", "google", "meta", "deepseek"]
ApiKey = Annotated[str, Header(alias="X-Api-Key", min_length=1, max_length=500)]
IdHilo = Annotated[str, Field(pattern=r"^[\w-]{8,64}$")]


@asynccontextmanager
async def ciclo(app: FastAPI):
    DATOS.mkdir(parents=True, exist_ok=True)
    async with (
        AsyncSqliteSaver.from_conn_string(str(DATOS / "conversaciones.db")) as saver,
        AsyncSqliteStore.from_conn_string(str(DATOS / "memoria.db")) as store,
    ):
        await saver.setup()
        await store.setup()
        app.state.store = store
        app.state.grafo = crear_grafo(saver, store)
        yield


app = FastAPI(title="Olmo", lifespan=ciclo)
# Solo responde a este equipo, aunque una web ajena apunte su dominio a 127.0.0.1.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def cabeceras(request: Request, call_next):
    r = await call_next(request)
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' https: data:; frame-ancestors 'none'; base-uri 'none'")
    r.headers["Referrer-Policy"] = "no-referrer"
    r.headers["Cache-Control"] = "no-cache"
    return r


@app.get("/api/proveedores")
def ver_proveedores():
    return [{"id": i, "nombre": p.nombre, "url_claves": p.url_claves} for i, p in proveedores.PROVEEDORES.items()]


@app.post("/api/proveedores/{proveedor}/modelos")
async def ver_modelos(proveedor: NombreProveedor, api_key: ApiKey):
    try:
        return await proveedores.listar_modelos(proveedor, api_key)
    except proveedores.ErrorProveedor as e:
        raise HTTPException(400, str(e)) from e


class PeticionChat(BaseModel):
    hilo: IdHilo
    mensaje: str = Field(min_length=1, max_length=8000)
    proveedor: NombreProveedor
    modelo: str = Field(min_length=1, max_length=200)


def _explicar(e: Exception, proveedor: str) -> str:
    if isinstance(e, GraphRecursionError):
        return "Me enredé buscando y preferí parar. Prueba con una petición más concreta."
    estado = getattr(e, "status_code", None) or getattr(e, "code", None)
    causa = e.__cause__
    if not isinstance(estado, int) and causa:
        estado = getattr(causa, "status_code", None) or getattr(causa, "code", None)
    if estado == 400 and "api key" in f"{e}{causa}".lower():
        estado = 401
    return proveedores.mensaje_por_estado(
        estado if isinstance(estado, int) else None, proveedores.PROVEEDORES[proveedor].nombre)


@app.post("/api/chat")
async def chat(p: PeticionChat, request: Request, api_key: ApiKey):
    async def eventos():
        def sse(datos: dict) -> str:
            return f"data: {json.dumps(datos, ensure_ascii=False)}\n\n"

        ultimo_id = None
        try:
            modelo = proveedores.crear_modelo(p.proveedor, p.modelo, api_key)
            async for modo, dato in request.app.state.grafo.astream(
                {"messages": [HumanMessage(p.mensaje)]},
                {"configurable": {"thread_id": p.hilo}, "recursion_limit": LIMITE_PASOS},
                context=Contexto(modelo),
                stream_mode=["messages", "custom"],
            ):
                if modo == "custom":
                    yield sse(dato)
                    continue
                trozo, _ = dato
                if isinstance(trozo, AIMessageChunk) and trozo.text:
                    if ultimo_id not in (None, trozo.id):
                        yield sse({"tipo": "parrafo"})
                    ultimo_id = trozo.id
                    yield sse({"tipo": "texto", "texto": str(trozo.text)})
            yield sse({"tipo": "fin"})
        except Exception as e:  # la respuesta ya empezó: el error viaja como un evento más
            # Solo el tipo: el detalle podría incluir fragmentos de la clave.
            log.error("Falló el turno con %s: %s", p.proveedor, type(e).__name__)
            yield sse({"tipo": "error", "mensaje": _explicar(e, p.proveedor)})

    return StreamingResponse(eventos(), media_type="text/event-stream")


@app.get("/api/hilos/{hilo}")
async def ver_hilo(hilo: str, request: Request):
    estado = await request.app.state.grafo.aget_state({"configurable": {"thread_id": hilo}})
    salida = []
    for m in estado.values.get("messages", []):
        if isinstance(m, ToolMessage):
            if m.artifact:
                salida.append({"rol": "tarjetas", "tarjetas": m.artifact})
        elif m.text.strip():
            salida.append({"rol": "persona" if isinstance(m, HumanMessage) else "olmo", "texto": str(m.text)})
    return salida


@app.get("/api/perfil")
async def ver_perfil(request: Request):
    return await perfil.leer(request.app.state.store)


class Valoracion(BaseModel):
    id: str = Field(max_length=100)
    titulo: str = Field(max_length=300)
    tipo: Literal["pelicula", "serie", "libro", "juego"]
    valor: Literal["interesa", "visto", "no"]


@app.post("/api/perfil/valoraciones")
async def valorar(v: Valoracion, request: Request):
    return await perfil.valorar(request.app.state.store, v.id, v.titulo, v.tipo, v.valor)


class Quitar(BaseModel):
    lista: Literal["me_gusta", "no_me_gusta", "contexto", "valoraciones"]
    valor: str


@app.post("/api/perfil/quitar")
async def quitar(q: Quitar, request: Request):
    return await perfil.quitar(request.app.state.store, q.lista, q.valor)


app.mount("/", StaticFiles(directory=RAIZ / "static", html=True), name="interfaz")
