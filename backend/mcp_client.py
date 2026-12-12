"""Cliente del MCP de IOL desde Python (Streamable HTTP + OAuth 2.0 con PKCE).

Primera vez:   python -m backend.mcp_client login    (abre el navegador para entrar a IOL; elegir "solo lectura")
Probar:        python -m backend.mcp_client tools
               python -m backend.mcp_client call get_caucion_rates '{"currency": "ARS"}'
Desde código:  from backend.mcp_client import llamar
               curva, caucion = llamar([("get_yield_curve", {"curve_id": "ars-cer-soberana"}),
                                       ("get_caucion_rates", {"currency": "ARS"})])

- Misma interfaz que el cliente "Posta" de los scripts: una lista de (tool, args) → lista de resultados,
  con la Exception en el lugar del que falló.
- Seguridad: solo deja pasar herramientas de consulta (get_*, list_*, simulate_*, validate_*).
  Nunca place_order ni nada que opere.
- Rate limit: como mucho MAX_POR_MINUTO llamadas por minuto entre todos los usos del proceso,
  y hasta EN_PARALELO a la vez dentro de un mismo llamar() (el orden de los resultados se respeta).
- Tokens: en IOL_TOKENS (por defecto .iol_tokens.json, en .gitignore). Nunca en el repo.
"""
from __future__ import annotations

import asyncio
import collections
import json
import os
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

URL = os.environ.get("IOL_MCP_URL", "https://mcp.invertironline.com")
RUTA_TOKENS = Path(os.environ.get("IOL_TOKENS", Path(__file__).resolve().parent.parent / ".iol_tokens.json"))
PUERTO_CALLBACK = int(os.environ.get("IOL_CALLBACK_PORT", "8765"))
REDIRECT = f"http://localhost:{PUERTO_CALLBACK}/callback"
MAX_POR_MINUTO = int(os.environ.get("IOL_MAX_POR_MINUTO", "30"))
TIMEOUT = float(os.environ.get("IOL_MCP_TIMEOUT", "30"))
EN_PARALELO = int(os.environ.get("IOL_EN_PARALELO", "1"))  # medido: IOL atiende en serie, en paralelo tarda más

PREFIJOS_PERMITIDOS = ("get_", "list_", "simulate_", "validate_")


class HerramientaNoPermitida(Exception):
    pass


class ErrorMCP(Exception):
    pass


def permitida(nombre: str) -> bool:
    return nombre.startswith(PREFIJOS_PERMITIDOS)


# ---------- rate limit (ventana deslizante de 60 s, compartida por todo el proceso) ----------
_llamadas: collections.deque[float] = collections.deque()
_lock_rl = threading.Lock()


def _esperar_turno() -> None:
    while True:
        with _lock_rl:
            ahora = time.monotonic()
            while _llamadas and ahora - _llamadas[0] > 60:
                _llamadas.popleft()
            if len(_llamadas) < MAX_POR_MINUTO:
                _llamadas.append(ahora)
                return
            espera = 60 - (ahora - _llamadas[0])
        time.sleep(max(espera, 0.1))


# ---------- OAuth ----------
class _AlmacenTokens:
    """TokenStorage del SDK de MCP sobre un archivo JSON local (fuera de git)."""

    def _leer(self) -> dict:
        try:
            return json.loads(RUTA_TOKENS.read_text(encoding="utf-8"))
        except (FileNotFoundError, json.JSONDecodeError):
            return {}

    def _escribir(self, clave: str, valor: dict) -> None:
        d = self._leer()
        d[clave] = valor
        RUTA_TOKENS.write_text(json.dumps(d, indent=1), encoding="utf-8")

    async def get_tokens(self):
        from mcp.shared.auth import OAuthToken
        t = self._leer().get("tokens")
        return OAuthToken.model_validate(t) if t else None

    async def set_tokens(self, tokens) -> None:
        self._escribir("tokens", tokens.model_dump(mode="json", exclude_none=True))

    async def get_client_info(self):
        from mcp.shared.auth import OAuthClientInformationFull
        c = self._leer().get("client")
        return OAuthClientInformationFull.model_validate(c) if c else None

    async def set_client_info(self, info) -> None:
        self._escribir("client", info.model_dump(mode="json", exclude_none=True))


def _esperar_callback() -> tuple[str, str | None]:
    """Levanta un servidor local un solo request para recibir ?code=&state= después del login."""
    recibido: dict[str, list[str]] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            q = parse_qs(urlparse(self.path).query)
            if "code" in q or "error" in q:
                recibido.update(q)
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("<h3>Listo, ya podés cerrar esta pestaña.</h3>".encode())

        def log_message(self, *_):
            pass

    srv = HTTPServer(("localhost", PUERTO_CALLBACK), Handler)
    srv.timeout = 300
    while not recibido:
        srv.handle_request()
    srv.server_close()
    if "error" in recibido:
        raise ErrorMCP(f"Login cancelado: {recibido['error'][0]}")
    return recibido["code"][0], recibido.get("state", [None])[0]


def _proveedor_oauth(interactivo: bool):
    from mcp.client.auth import OAuthClientProvider
    from mcp.shared.auth import AuthorizationCodeResult, OAuthClientMetadata

    async def redirigir(url: str) -> None:
        if not interactivo:
            raise ErrorMCP("No hay sesión de IOL o venció: corré `python -m backend.mcp_client login`.")
        print(f"\nAbrí este link para entrar a IOL (si no se abre solo):\n{url}\n", file=sys.stderr)
        webbrowser.open(url)

    async def callback() -> AuthorizationCodeResult:
        code, state = await asyncio.to_thread(_esperar_callback)
        return AuthorizationCodeResult(code=code, state=state)

    meta = OAuthClientMetadata(client_name="Copiloto Inversor (hackatón)", redirect_uris=[REDIRECT],
                               grant_types=["authorization_code", "refresh_token"], response_types=["code"],
                               token_endpoint_auth_method="none")
    return OAuthClientProvider(server_url=URL, client_metadata=meta, storage=_AlmacenTokens(),
                               redirect_handler=redirigir, callback_handler=callback)


# ---------- llamadas ----------
def _parsear(res) -> Any:
    textos = [c.text for c in (res.content or []) if getattr(c, "type", None) == "text"]
    if res.is_error:
        raise ErrorMCP(" ".join(textos) or "error desconocido")
    if res.structured_content is not None:
        return res.structured_content
    texto = "\n".join(textos)
    try:
        return json.loads(texto)
    except json.JSONDecodeError:
        return texto


async def _sesion(trabajo, interactivo: bool = False):
    from mcp import ClientSession
    from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

    http = create_mcp_http_client(auth=_proveedor_oauth(interactivo))
    async with http, streamable_http_client(URL, http_client=http) as streams:
        leer, escribir = streams[0], streams[1]
        async with ClientSession(leer, escribir) as s:
            await s.initialize()
            return await trabajo(s)


async def llamar_async(llamadas: list[tuple[str, dict]], interactivo: bool = False) -> list[Any]:
    for nombre, _ in llamadas:
        if not permitida(nombre):
            raise HerramientaNoPermitida(f"{nombre}: el Copiloto solo consulta, nunca opera.")

    sem = asyncio.Semaphore(EN_PARALELO)

    async def una(s, nombre: str, args: dict) -> Any:
        async with sem:
            await asyncio.to_thread(_esperar_turno)
            try:
                return _parsear(await s.call_tool(nombre, args, read_timeout_seconds=TIMEOUT))
            except Exception as e:  # noqa: BLE001 — se devuelve en su lugar, como Posta
                return e

    async def trabajo(s):
        return list(await asyncio.gather(*(una(s, n, a) for n, a in llamadas)))

    return await _sesion(trabajo, interactivo)


def llamar(llamadas: list[tuple[str, dict]], interactivo: bool = False) -> list[Any]:
    return asyncio.run(llamar_async(llamadas, interactivo))


def herramientas(interactivo: bool = False) -> list[str]:
    async def trabajo(s):
        return [t.name for t in (await s.list_tools()).tools]
    return asyncio.run(_sesion(trabajo, interactivo))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "tools"
    if cmd in ("login", "tools"):
        print("\n".join(herramientas(interactivo=True)))
    elif cmd == "call":
        args = json.loads(sys.argv[3]) if len(sys.argv) > 3 else {}
        print(json.dumps(llamar([(sys.argv[2], args)], interactivo=True)[0], ensure_ascii=False, indent=1, default=str))
    else:
        sys.exit(__doc__)
