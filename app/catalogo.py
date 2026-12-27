"""Búsqueda en catálogos públicos que no piden clave.

Películas: Wikipedia · Series: TVMaze · Libros: Open Library · Juegos: Steam
"""

import asyncio
import html
import logging
import os
import re
from typing import Literal

import httpx

Tipo = Literal["pelicula", "serie", "libro", "juego"]
POR_CONSULTA = 2
PAIS = os.getenv("PAIS", "us")  # país para los precios de Steam
log = logging.getLogger(__name__)


def _limpiar(texto: str | None, largo: int = 280) -> str:
    texto = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", texto or ""))).strip()
    return texto if len(texto) <= largo else texto[:largo].rsplit(" ", 1)[0] + "…"


def _ficha(id_: str, tipo: Tipo, titulo: str, url: str, **extra) -> dict:
    base = {"anio": None, "autor": None, "generos": [], "imagen": None,
            "puntuacion": None, "detalle": None, "sinopsis": ""}
    return {"id": id_, "tipo": tipo, "titulo": titulo, "url": url, **base, **extra}


async def _json(http: httpx.AsyncClient, url: str, params: dict):
    r = await http.get(url, params=params)
    r.raise_for_status()
    return r.json()


async def _peliculas(http, consulta):
    datos = await _json(http, "https://en.wikipedia.org/w/api.php", {
        "action": "query", "format": "json", "generator": "search",
        "gsrsearch": f'{consulta} hastemplate:"Infobox film"', "gsrlimit": POR_CONSULTA,
        "prop": "extracts|pageimages|info|description|langlinks", "exintro": 1, "explaintext": 1,
        "exchars": 500, "exlimit": "max", "pithumbsize": 330, "pilicense": "any",
        "inprop": "url", "lllang": "es",
    })
    paginas = sorted(datos.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 0))
    fichas = []
    for p in paginas:
        desc = p.get("description", "")
        anio = re.search(r"\b(?:18|19|20)\d\d\b", desc)
        es = p.get("langlinks", [{}])[0].get("*")
        titulo = re.sub(r"\s*\((?:[^)]*film|película[^)]*)\)$", "", es or p["title"])
        original = re.sub(r"\s*\([^)]*film\)$", "", p["title"])
        fichas.append(_ficha(
            f"pelicula:{p['pageid']}", "pelicula", titulo, p["fullurl"],
            anio=int(anio[0]) if anio else None,
            imagen=p.get("thumbnail", {}).get("source"),
            detalle=f"Título en inglés: {original}" if original != titulo else None,
            sinopsis=_limpiar(p.get("extract"), 450),
        ))
    return fichas


async def _series(http, consulta):
    datos = await _json(http, "https://api.tvmaze.com/search/shows", {"q": consulta})
    fichas = []
    for s in (d["show"] for d in datos[:POR_CONSULTA]):
        canal = s.get("webChannel") or s.get("network") or {}
        nota = (s.get("rating") or {}).get("average")
        fichas.append(_ficha(
            f"serie:{s['id']}", "serie", s["name"], s["url"],
            anio=int(s["premiered"][:4]) if s.get("premiered") else None,
            generos=s.get("genres", []), imagen=(s.get("image") or {}).get("medium"),
            puntuacion=f"{nota}/10 en TVMaze" if nota else None,
            detalle=f"Emisión original: {canal['name']}" if canal.get("name") else None,
            sinopsis=_limpiar(s.get("summary")),
        ))
    return fichas


async def _libros(http, consulta):
    datos = await _json(http, "https://openlibrary.org/search.json", {
        "q": consulta, "limit": POR_CONSULTA,
        "fields": "key,title,author_name,first_publish_year,cover_i,subject,ratings_average,number_of_pages_median",
    })
    fichas = []
    for d in datos.get("docs", []):
        nota, paginas = d.get("ratings_average"), d.get("number_of_pages_median")
        fichas.append(_ficha(
            f"libro:{d['key'].rsplit('/', 1)[-1]}", "libro", d["title"], f"https://openlibrary.org{d['key']}",
            anio=d.get("first_publish_year"), autor=", ".join(d.get("author_name", [])[:2]) or None,
            generos=[s for s in d.get("subject", []) if ":" not in s][:5],
            imagen=f"https://covers.openlibrary.org/b/id/{d['cover_i']}-M.jpg" if d.get("cover_i") else None,
            puntuacion=f"{nota:.1f}/5 en Open Library" if nota else None,
            detalle=f"{paginas} páginas" if paginas else None,
        ))
    return fichas


async def _juegos(http, consulta):
    datos = await _json(http, "https://store.steampowered.com/api/storesearch/",
                        {"term": consulta, "cc": PAIS, "l": "spanish"})

    async def detalle(item):
        appid = str(item["id"])
        info = await _json(http, "https://store.steampowered.com/api/appdetails",
                           {"appids": appid, "cc": PAIS, "l": "spanish"})
        d = ((info or {}).get(appid) or {}).get("data") or {}
        if d.get("type") != "game":  # descarta DLC, bandas sonoras y demos
            return None
        anio = re.search(r"\b(?:19|20)\d\d\b", d.get("release_date", {}).get("date", ""))
        precio = "Gratis" if d.get("is_free") else (d.get("price_overview") or {}).get("final_formatted")
        nota = (d.get("metacritic") or {}).get("score")
        return _ficha(
            f"juego:{appid}", "juego", d["name"], f"https://store.steampowered.com/app/{appid}/",
            anio=int(anio[0]) if anio else None, autor=", ".join(d.get("developers", [])[:2]) or None,
            generos=[g["description"] for g in d.get("genres", [])][:5], imagen=d.get("header_image"),
            puntuacion=f"{nota}/100 en Metacritic" if nota else None,
            detalle=f"{precio} en Steam" if precio else None, sinopsis=_limpiar(d.get("short_description")),
        )

    fichas = await asyncio.gather(*(detalle(i) for i in datos.get("items", [])[:POR_CONSULTA]))
    return [f for f in fichas if f]


_BUSCADORES = {"pelicula": _peliculas, "serie": _series, "libro": _libros, "juego": _juegos}


async def buscar(tipo: Tipo, consultas: list[str]) -> tuple[list[dict], list[str]]:
    """Busca en paralelo. Devuelve (fichas sin repetir, consultas que fallaron)."""
    async with httpx.AsyncClient(
        timeout=12, follow_redirects=True, headers={"User-Agent": "RecomendadorLocal/1.0"}
    ) as http:
        resultados = await asyncio.gather(
            *(_BUSCADORES[tipo](http, c) for c in consultas), return_exceptions=True)
    fichas, fallidas = {}, []
    for consulta, r in zip(consultas, resultados):
        if isinstance(r, BaseException):
            log.warning("Falló la búsqueda de %s: %s", tipo, type(r).__name__)
            fallidas.append(consulta)
        else:
            fichas.update((f["id"], f) for f in r)
    return list(fichas.values()), fallidas
