"""Los cinco proveedores: validar la clave, listar modelos y crear el chat model."""

import re
from dataclasses import dataclass

import httpx
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel
from langchain_deepseek import ChatDeepSeek
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_openai import ChatOpenAI

META_URL = "https://api.meta.ai/v1"


@dataclass(frozen=True)
class Proveedor:
    nombre: str
    url_modelos: str
    url_claves: str
    incluir: str  # regex: modelos de chat
    preferido: str  # regex: cuál dejar elegido por defecto
    excluir: str = r"$^"


PROVEEDORES = {
    "anthropic": Proveedor(
        "Anthropic", "https://api.anthropic.com/v1/models?limit=1000",
        "https://platform.claude.com/settings/keys", r"^claude-", r"sonnet",
    ),
    "openai": Proveedor(
        "OpenAI", "https://api.openai.com/v1/models",
        "https://platform.openai.com/api-keys", r"^(gpt-|o\d)", r"^gpt-[\d.]+-mini",
        r"audio|realtime|image|tts|transcribe|embedding|instruct|search|codex|live|deep-research",
    ),
    "google": Proveedor(
        "Google", "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000",
        "https://aistudio.google.com/apikey", r"^gemini-", r"flash(?!-lite)",
        r"image|tts|embedding|live|audio|computer-use|robotics",
    ),
    "meta": Proveedor(
        "Meta", f"{META_URL}/models", "https://dev.meta.ai", r".",
        # El nivel "contributor" puede usar tus datos para entrenar: nunca por defecto.
        r"^muse-spark(?!.*contributor)", r"image|embedding|video",
    ),
    "deepseek": Proveedor(
        "DeepSeek", "https://api.deepseek.com/models",
        "https://platform.deepseek.com/api_keys", r"^deepseek-", r"flash",
    ),
}


class ErrorProveedor(Exception):
    """Error con un mensaje apto para mostrarse al usuario."""


def mensaje_por_estado(estado: int | None, nombre: str) -> str:
    if estado in (401, 403):
        return f"{nombre} rechazó la API key. Revisa que esté completa y activa."
    if estado == 402:
        return f"Tu cuenta de {nombre} no tiene saldo."
    if estado == 404:
        return f"{nombre} no encontró ese modelo. Elige otro en Ajustes."
    if estado == 429:
        return f"{nombre} alcanzó su límite de uso o tu cuenta no tiene saldo. Espera un momento o cambia de proveedor."
    if estado and estado >= 500:
        return f"{nombre} tiene problemas en este momento. Inténtalo de nuevo o cambia de proveedor."
    if estado == 400:
        return f"{nombre} rechazó la solicitud. Puede que el modelo elegido no admita herramientas: prueba con otro."
    return f"No pude conectar con {nombre}. Revisa tu conexión e inténtalo de nuevo."


def _cabeceras(proveedor: str, api_key: str) -> dict[str, str]:
    if proveedor == "anthropic":
        return {"x-api-key": api_key, "anthropic-version": "2023-06-01"}
    if proveedor == "google":
        return {"x-goog-api-key": api_key}
    return {"Authorization": f"Bearer {api_key}"}


def filtrar_modelos(proveedor: str, datos: dict) -> list[str]:
    p = PROVEEDORES[proveedor]
    if proveedor == "google":
        ids = [
            m["name"].removeprefix("models/") for m in datos.get("models", [])
            if "generateContent" in m.get("supportedGenerationMethods", [])
        ]
        ids.sort(reverse=True)
    else:
        modelos = datos.get("data", [])
        if proveedor == "openai":
            modelos = sorted(modelos, key=lambda m: m.get("created", 0), reverse=True)
        ids = [m["id"] for m in modelos]
    return [i for i in ids if re.search(p.incluir, i) and not re.search(p.excluir, i)]


async def listar_modelos(proveedor: str, api_key: str) -> dict:
    """Comprueba la clave y devuelve los modelos a los que da acceso."""
    p = PROVEEDORES[proveedor]
    try:
        async with httpx.AsyncClient(timeout=15) as http:
            r = await http.get(p.url_modelos, headers=_cabeceras(proveedor, api_key))
    except (httpx.HTTPError, UnicodeError) as e:
        raise ErrorProveedor(mensaje_por_estado(None, p.nombre)) from e
    if r.status_code != 200:
        # Google responde 400 cuando la clave no es válida.
        raise ErrorProveedor(mensaje_por_estado(401 if r.status_code == 400 else r.status_code, p.nombre))
    modelos = filtrar_modelos(proveedor, r.json())
    if not modelos:
        raise ErrorProveedor(f"La clave de {p.nombre} funciona, pero no da acceso a modelos de chat.")
    preferido = next((m for m in modelos if re.search(p.preferido, m)), modelos[0])
    return {"modelos": modelos, "preferido": preferido}


def crear_modelo(proveedor: str, modelo: str, api_key: str) -> BaseChatModel:
    comun = {"model": modelo, "api_key": api_key, "timeout": 90, "max_retries": 1}
    if proveedor == "anthropic":
        return ChatAnthropic(**comun, max_tokens=8000)
    if proveedor == "openai":
        return ChatOpenAI(**comun, use_responses_api=True)
    if proveedor == "google":
        return ChatGoogleGenerativeAI(**comun)
    if proveedor == "meta":
        return ChatOpenAI(**comun, base_url=META_URL, use_responses_api=False)
    if proveedor == "deepseek":
        # Con razonamiento activo, DeepSeek exige reenviar reasoning_content junto a las
        # herramientas y langchain-deepseek no lo hace: respondería 400.
        return ChatDeepSeek(**comun, extra_body={"thinking": {"type": "disabled"}})
    raise ValueError(f"Proveedor desconocido: {proveedor}")
