"""Memoria de gustos: vive en el Store de LangGraph y se comparte entre conversaciones."""

import asyncio

from langgraph.store.base import BaseStore

ESPACIO, CLAVE = ("perfil",), "local"
LISTAS = ("me_gusta", "no_me_gusta", "contexto")
_candado = asyncio.Lock()


async def leer(store: BaseStore) -> dict:
    item = await store.aget(ESPACIO, CLAVE)
    return {**{l: [] for l in LISTAS}, "valoraciones": {}, **(item.value if item else {})}


async def anotar(store: BaseStore, **nuevos: list[str]) -> dict:
    async with _candado:
        perfil = await leer(store)
        for lista, valores in nuevos.items():
            vistos = {v.casefold() for v in perfil[lista]}
            for v in (v.strip() for v in valores):
                if v and v.casefold() not in vistos:
                    vistos.add(v.casefold())
                    perfil[lista].append(v)
        await store.aput(ESPACIO, CLAVE, perfil)
        return perfil


async def valorar(store: BaseStore, id_: str, titulo: str, tipo: str, valor: str) -> dict:
    async with _candado:
        perfil = await leer(store)
        perfil["valoraciones"][id_] = {"titulo": titulo, "tipo": tipo, "valor": valor}
        await store.aput(ESPACIO, CLAVE, perfil)
        return perfil


async def quitar(store: BaseStore, lista: str, valor: str) -> dict:
    async with _candado:
        perfil = await leer(store)
        if lista == "valoraciones":
            perfil[lista].pop(valor, None)
        else:
            perfil[lista] = [v for v in perfil[lista] if v != valor]
        await store.aput(ESPACIO, CLAVE, perfil)
        return perfil
