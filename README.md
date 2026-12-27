# Olmo

Un búho mentor que recomienda qué ver, leer o jugar. Funciona en tu equipo, con tu propia API key de Anthropic, OpenAI, Google, Meta o DeepSeek.

## Arrancar

Requiere Python 3.11 o superior.

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --port 8000
```

Abre http://127.0.0.1:8000, pulsa **Conectar un modelo** y pega una clave.

## Cómo funciona

```
mensaje → olmo (modelo) ⇄ herramientas → respuesta
```

| Archivo | Qué hace |
|---|---|
| `app/agente.py` | Personalidad, herramientas y grafo de LangGraph |
| `app/proveedores.py` | Los cinco proveedores, con LangChain |
| `app/catalogo.py` | Wikipedia (películas), TVMaze (series), Open Library (libros), Steam (juegos) |
| `app/perfil.py` | Memoria de gustos, común a todas las conversaciones |
| `app/main.py` | API y transmisión de respuestas |
| `app/static/` | Interfaz y avatar, sin compilación |

- **Sin inventos:** una tarjeta solo aparece si la obra salió de un catálogo real.
- **Cambio de proveedor:** puedes cambiarlo a mitad de la conversación.
- **Claves:** viven en el navegador y el servidor no las guarda.
- **Datos:** conversaciones y gustos se guardan en `datos/`. Borra esa carpeta, con el servidor apagado, para empezar de cero.

La variable `PAIS` (por ejemplo `PAIS=co`) cambia el país de los precios de Steam.

La aplicación es para uso personal: no tiene cuentas de usuario, así que no la publiques en internet tal como está.

## Pruebas

```bash
.venv/bin/python -m pytest
```
