import json

import pytest
from fastapi.testclient import TestClient
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult

from app import catalogo, main, proveedores
from app.agente import compactar

CLAVE = "sk-secreta-que-no-debe-guardarse"
FICHA = catalogo._ficha("serie:1", "serie", "Severance", "https://example.com", anio=2022)


class ModeloGuion(BaseChatModel):
    """Modelo falso que sigue un guion y guarda lo que recibe."""

    guion: list
    recibido: list = []
    api_key: str = CLAVE

    @property
    def _llm_type(self):
        return "guion"

    def bind_tools(self, tools, **kwargs):
        return self

    def _siguiente(self, messages):
        self.recibido.append(messages)
        paso = self.guion.pop(0)
        if isinstance(paso, Exception):
            raise paso
        return paso

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        return ChatResult(generations=[ChatGeneration(message=self._siguiente(messages))])

    def _stream(self, messages, stop=None, run_manager=None, **kwargs):
        m = self._siguiente(messages)
        yield ChatGenerationChunk(message=AIMessageChunk(
            content=m.content, tool_calls=m.tool_calls, id=m.id))


def llamada(nombre, **args):
    return AIMessage("", tool_calls=[{"name": nombre, "args": args, "id": f"t-{nombre}-{id(args)}"}])


def rec(id_):
    return {"id": id_, "papel": "apuesta segura", "por_que": "Te va el misterio.", "ojo": "Es lenta."}


@pytest.fixture
def cliente(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATOS", tmp_path)

    async def buscar(tipo, consultas):
        return [FICHA], []

    monkeypatch.setattr(catalogo, "buscar", buscar)
    with TestClient(main.app, base_url="http://127.0.0.1") as c:
        yield c


def conversar(cliente, monkeypatch, guion, mensaje="hola", hilo="hilo-prueba"):
    modelo = ModeloGuion(guion=guion, recibido=[])
    monkeypatch.setattr(proveedores, "crear_modelo", lambda *a: modelo)
    r = cliente.post("/api/chat", headers={"X-Api-Key": CLAVE}, json={
        "hilo": hilo, "mensaje": mensaje, "proveedor": "anthropic", "modelo": "x"})
    assert r.status_code == 200, r.text
    return [json.loads(l[6:]) for l in r.text.splitlines() if l.startswith("data: ")], modelo


def test_turno_completo_y_clave_fuera_del_disco(cliente, monkeypatch, tmp_path):
    eventos, _ = conversar(cliente, monkeypatch, [
        llamada("recordar_gustos", me_gusta=["misterio"]),
        llamada("buscar_catalogo", tipo="serie", consultas=["Severance"]),
        llamada("presentar_recomendaciones", recomendaciones=[rec("serie:1")]),
        AIMessage("Yo empezaría por esa."),
    ])
    assert [e["tipo"] for e in eventos] == ["perfil", "buscando", "tarjetas", "texto", "fin"]
    assert eventos[2]["tarjetas"][0]["titulo"] == "Severance"
    assert cliente.get("/api/perfil").json()["me_gusta"] == ["misterio"]
    assert [m["rol"] for m in cliente.get("/api/hilos/hilo-prueba").json()] == ["persona", "tarjetas", "olmo"]
    archivos = [f for f in tmp_path.rglob("*") if f.is_file()]
    assert archivos and all(CLAVE.encode() not in f.read_bytes() for f in archivos)


def test_rechaza_recomendaciones_inventadas(cliente, monkeypatch):
    eventos, modelo = conversar(cliente, monkeypatch, [
        llamada("presentar_recomendaciones", recomendaciones=[rec("serie:999")]), AIMessage("Perdón.")])
    assert "tarjetas" not in [e["tipo"] for e in eventos]
    assert "serie:999" in modelo.recibido[1][-1].text


def test_memoria_entre_conversaciones_y_cambio_de_proveedor(cliente, monkeypatch):
    conversar(cliente, monkeypatch, [
        llamada("buscar_catalogo", tipo="serie", consultas=["Severance"]),
        llamada("presentar_recomendaciones", recomendaciones=[rec("serie:1")]), AIMessage("Listo.")])
    cliente.post("/api/perfil/valoraciones", json={
        "id": "serie:1", "titulo": "Severance", "tipo": "serie", "valor": "visto"})
    _, modelo = conversar(cliente, monkeypatch, [AIMessage("ok")], "otra")
    sistema, *resto = modelo.recibido[0]
    assert "Ya recomendado en esta charla: Severance" in sistema.text
    assert [(type(m), m.text) for m in resto] == [
        (HumanMessage, "hola"), (AIMessage, "Listo."), (HumanMessage, "otra")]
    _, modelo = conversar(cliente, monkeypatch, [AIMessage("ok")], hilo="hilo-nuevo")
    assert "Ya lo conoce: Severance (serie)" in modelo.recibido[0][0].text
    r = cliente.post("/api/perfil/quitar", json={"lista": "valoraciones", "valor": "serie:1"})
    assert r.json()["valoraciones"] == {}


def test_bucle_y_error_no_rompen_el_hilo(cliente, monkeypatch):
    bucle = [llamada("buscar_catalogo", tipo="serie", consultas=["x"]) for _ in range(20)]
    eventos, _ = conversar(cliente, monkeypatch, bucle)
    assert "enredé" in eventos[-1]["mensaje"]

    class Fallo(Exception):
        status_code = 401

    eventos, _ = conversar(cliente, monkeypatch, [Fallo(CLAVE)])
    assert "rechazó la API key" in eventos[-1]["mensaje"] and CLAVE not in str(eventos)
    eventos, _ = conversar(cliente, monkeypatch, [AIMessage("De vuelta.")])
    assert eventos[-1]["tipo"] == "fin"


def test_compactar_conserva_el_turno_en_curso():
    actual = [HumanMessage("b"), llamada("x"), ToolMessage("r", tool_call_id="1")]
    previo = [HumanMessage("a"), llamada("x"), ToolMessage("r", tool_call_id="0"),
              AIMessage([{"type": "thinking", "thinking": "…", "signature": "z"}, {"type": "text", "text": "A"}])]
    salida = compactar(previo + actual)
    assert [m.content for m in salida[:2]] == ["a", "A"] and salida[2:] == actual


def test_filtra_modelos():
    openai = {"data": [{"id": "gpt-4o", "created": 1}, {"id": "gpt-9", "created": 9}, {"id": "gpt-image-2", "created": 10}]}
    assert proveedores.filtrar_modelos("openai", openai) == ["gpt-9", "gpt-4o"]
    google = {"models": [
        {"name": "models/gemini-9-flash", "supportedGenerationMethods": ["generateContent"]},
        {"name": "models/gemini-embedding", "supportedGenerationMethods": ["embedContent"]}]}
    assert proveedores.filtrar_modelos("google", google) == ["gemini-9-flash"]


def test_solo_atiende_a_este_equipo(cliente):
    assert cliente.get("/api/perfil", headers={"Host": "malo.example"}).status_code == 400
