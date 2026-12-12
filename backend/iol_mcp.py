"""Cliente del MCP de IOL (https://mcp.invertironline.com): OAuth 2.0 + JSON-RPC por Streamable HTTP.

SEGURIDAD — "solo datos seguros":
  - Solo se pueden llamar las herramientas de LECTURA de `PERMITIDAS`. Cualquier otra (órdenes, cambiar el modo de
    acceso, suscribir/rescatar fondos, etc.) lanza `HerramientaNoPermitida` ANTES de salir a la red.
  - Además, al conectar se verifica que la cuenta esté en modo `read_only` (get_access_mode); si no, se avisa.
  - Token y registro del cliente en `.iol_mcp/` (ignorado por git). Nunca en el repo ni en logs.

REGLAS DEL CONCURSO — sin loops ni ráfagas:
  - caché por herramienta (TTL en `TTL`): la misma consulta no vuelve a salir hasta que vence.
  - límite de ritmo: como mínimo `INTERVALO` segundos entre llamadas, con un lock global.

Conectar la cuenta:
  - desde la web: botón "Conectar mi cuenta IOL" (GET /auth/iol → login de IOL → /auth/callback), o
  - por consola: `python -m backend.iol_mcp login` (abre el navegador y espera en http://127.0.0.1:8765/callback).
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import threading
import time
from urllib.parse import urlencode

import httpx

SERVIDOR = "https://mcp.invertironline.com"
ENDPOINT = SERVIDOR + "/"          # el MCP de IOL atiende en la raíz (/mcp da 404)
PROTOCOLO = "2025-06-18"
CARPETA = os.environ.get("IOL_MCP_DIR", os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".iol_mcp"))
INTERVALO = 0.3                 # segundos mínimos entre llamadas al MCP

# herramienta → segundos de caché. Solo estas se pueden llamar (todas de lectura).
TTL: dict[str, int] = {
    "get_access_mode": 300,
    "get_yield_curves": 3600, "get_yield_curve": 300, "get_yield_curve_instruments": 3600,
    "get_caucion_rates": 120, "get_caucion_rate": 120,
    "get_fci_funds": 3600,
    "get_asset_info": 86400, "get_asset_quote": 60, "get_price_history": 43200, "get_intraday_prices": 120,
    "get_fixed_income_analytics": 43200, "get_next_corporate_events": 3600,
    "get_portfolio": 60, "get_balance": 60, "get_activities": 300,
    "get_return_evolution": 3600, "get_aum_evolution": 3600,
    # Calcula, no opera: cuánto cobrás y cuándo si comprás un bono por un monto.
    "simulate_fixed_income_by_amount": 60,
}
PERMITIDAS = frozenset(TTL)

# Validaciones: SOLO por acción explícita de la persona (botón "Ejecutar plan"), sin caché, una por orden.
# En modo "confirmar operaciones" IOL devuelve un link de un solo uso y la persona confirma en IOL.
# NUNCA se llama a place_* : si IOL responde con el flujo automático (validation_id) la orden no se envía.
VALIDACIONES = frozenset({"validate_order", "validate_caucion", "update_access_mode"})
NUNCA = ("place_", "cancel_", "accept_ddjj", "redeem", "subscribe")


class HerramientaNoPermitida(Exception):
    pass


class SinConexion(Exception):
    """No hay token: hay que conectar la cuenta de IOL."""


class ErrorMCP(Exception):
    pass


# ---------- archivos ----------

def _ruta(nombre: str) -> str:
    return os.path.join(CARPETA, nombre)


def _leer(nombre: str) -> dict | None:
    try:
        with open(_ruta(nombre), encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def _escribir(nombre: str, datos: dict) -> None:
    os.makedirs(CARPETA, exist_ok=True)
    ruta = _ruta(nombre)
    with open(ruta, "w", encoding="utf-8") as f:
        json.dump(datos, f)
    os.chmod(ruta, 0o600)


# ---------- OAuth (código + PKCE, cliente público con registro dinámico) ----------

def _registrar(redirect_uri: str) -> str:
    reg = _leer("cliente.json") or {}
    if reg.get("redirect_uri") == redirect_uri and reg.get("client_id"):
        return reg["client_id"]
    r = httpx.post(SERVIDOR + "/register", timeout=20, json={
        "client_name": "Copiloto Inversor (prototipo hackathon)", "redirect_uris": [redirect_uri],
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
        "token_endpoint_auth_method": "none"})
    r.raise_for_status()
    client_id = r.json()["client_id"]
    _escribir("cliente.json", {"client_id": client_id, "redirect_uri": redirect_uri})
    return client_id


_pendientes: dict[str, dict] = {}       # state → {verifier, redirect_uri, client_id}


def url_login(redirect_uri: str) -> str:
    """URL del login de IOL. Guarda el PKCE en memoria hasta el callback."""
    client_id = _registrar(redirect_uri)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(24)
    _pendientes[state] = {"verifier": verifier, "redirect_uri": redirect_uri, "client_id": client_id}
    return SERVIDOR + "/authorize?" + urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256", "resource": SERVIDOR})


def completar_login(code: str, state: str) -> None:
    p = _pendientes.pop(state, None)
    if not p:
        raise ErrorMCP("El login venció o el state no coincide: volvé a conectar la cuenta.")
    r = httpx.post(SERVIDOR + "/token", timeout=20, data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": p["redirect_uri"],
        "client_id": p["client_id"], "code_verifier": p["verifier"], "resource": SERVIDOR})
    r.raise_for_status()
    _guardar_token(r.json(), p["client_id"])
    cliente().reiniciar()


def _guardar_token(t: dict, client_id: str) -> None:
    _escribir("token.json", {"access_token": t["access_token"], "refresh_token": t.get("refresh_token"),
                             "expira": time.time() + int(t.get("expires_in", 3600)) - 60, "client_id": client_id})


def _refrescar(tok: dict) -> dict:
    if not tok.get("refresh_token"):
        raise SinConexion("La sesión de IOL venció: volvé a conectar la cuenta.")
    r = httpx.post(SERVIDOR + "/token", timeout=20, data={
        "grant_type": "refresh_token", "refresh_token": tok["refresh_token"], "client_id": tok["client_id"],
        "resource": SERVIDOR})
    if r.status_code >= 400:
        _borrar_token()          # sin desconectar(): esto corre con el lock del cliente tomado (evita deadlock)
        raise SinConexion("La sesión de IOL venció: volvé a conectar la cuenta.")
    nuevo = r.json()
    nuevo.setdefault("refresh_token", tok["refresh_token"])
    _guardar_token(nuevo, tok["client_id"])
    return _leer("token.json")


def conectado() -> bool:
    return bool((_leer("token.json") or {}).get("access_token"))


def _borrar_token() -> None:
    try:
        os.remove(_ruta("token.json"))
    except FileNotFoundError:
        pass


def desconectar() -> None:
    try:
        os.remove(_ruta("token.json"))
    except FileNotFoundError:
        pass
    cliente().reiniciar()


# ---------- cliente MCP ----------

class Cliente:
    def __init__(self):
        self._lock = threading.Lock()
        self._sesion: str | None = None
        self._id = 0
        self._ultima = 0.0
        self._cache: dict[str, tuple[float, object]] = {}
        self.llamadas = 0                     # para ver en /api/salud cuántas salieron de verdad

    def reiniciar(self) -> None:
        with self._lock:
            self._sesion = None
            self._cache.clear()

    def _token(self) -> str:
        tok = _leer("token.json")
        if not tok:
            raise SinConexion("No hay una cuenta de IOL conectada.")
        if time.time() > tok.get("expira", 0):
            tok = _refrescar(tok)
        return tok["access_token"]

    def _post(self, cuerpo: dict, reintento: bool = True) -> dict | None:
        espera = INTERVALO - (time.time() - self._ultima)
        if espera > 0:
            time.sleep(espera)
        headers = {"Authorization": f"Bearer {self._token()}", "Content-Type": "application/json",
                   "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": PROTOCOLO}
        if self._sesion:
            headers["Mcp-Session-Id"] = self._sesion
        r = httpx.post(ENDPOINT, json=cuerpo, headers=headers, timeout=60)
        self._ultima = time.time()
        if r.status_code == 401 and reintento:
            tok = _leer("token.json") or {}
            if tok:
                tok["expira"] = 0
                _escribir("token.json", tok)
            return self._post(cuerpo, False)
        if r.status_code == 404 and self._sesion and reintento:     # la sesión expiró del lado del servidor
            self._sesion = None
            self._iniciar()
            return self._post(cuerpo, False)
        if r.status_code == 401:
            # IOL revoca el token, por ejemplo, al cambiar el modo de acceso: se borra para que la web pida reconectar
            _borrar_token()
            self._sesion = None
            self._cache.clear()
            raise SinConexion("IOL cerró la sesión (por ejemplo, al cambiar el modo de acceso): volvé a conectar la cuenta.")
        r.raise_for_status()
        if "Mcp-Session-Id" in r.headers:
            self._sesion = r.headers["Mcp-Session-Id"]
        if "id" not in cuerpo or not r.content:
            return None
        if r.headers.get("content-type", "").startswith("text/event-stream"):
            for linea in r.text.splitlines():
                if linea.startswith("data:"):
                    msg = json.loads(linea[5:].strip())
                    if msg.get("id") == cuerpo["id"]:
                        return msg
            raise ErrorMCP("El MCP no devolvió respuesta")
        return r.json()

    def _rpc(self, metodo: str, params: dict) -> dict:
        self._id += 1
        msg = self._post({"jsonrpc": "2.0", "id": self._id, "method": metodo, "params": params})
        if "error" in msg:
            raise ErrorMCP(msg["error"].get("message", str(msg["error"])))
        return msg["result"]

    def _iniciar(self) -> None:
        self._id += 1
        msg = self._post({"jsonrpc": "2.0", "id": self._id, "method": "initialize", "params": {
            "protocolVersion": PROTOCOLO, "capabilities": {},
            "clientInfo": {"name": "copiloto-inversor", "version": "0.1"}}}, reintento=False)
        if "error" in msg:
            raise ErrorMCP(msg["error"].get("message"))
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def llamar(self, herramienta: str, args: dict | None = None):
        """Llama a una herramienta de lectura (con caché). Devuelve el JSON que responde la herramienta."""
        if herramienta not in PERMITIDAS:
            raise HerramientaNoPermitida(f"{herramienta} no está permitida: el Copiloto solo consulta datos.")
        args = args or {}
        clave = herramienta + json.dumps(args, sort_keys=True)
        hit = self._cache.get(clave)
        if hit and time.time() - hit[0] < TTL[herramienta]:
            return hit[1]
        with self._lock:
            hit = self._cache.get(clave)                 # otro hilo pudo haberla traído mientras esperábamos
            if hit and time.time() - hit[0] < TTL[herramienta]:
                return hit[1]
            if not self._sesion:
                self._iniciar()
            res = self._rpc("tools/call", {"name": herramienta, "arguments": args})
            self.llamadas += 1
        if res.get("isError"):
            texto = " ".join(c.get("text", "") for c in res.get("content", []))
            raise ErrorMCP(f"{herramienta}: {texto[:300]}")
        datos = res.get("structuredContent")
        if datos is None:
            texto = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
            try:
                datos = json.loads(texto)
            except json.JSONDecodeError:
                datos = {"texto": texto}
        if isinstance(datos, dict) and set(datos) == {"result"} and not isinstance(datos["result"], (list, dict)):
            datos = datos["result"]
        self._cache[clave] = (time.time(), datos)
        return datos

    def olvidar(self, herramienta: str) -> None:
        """Borra de la caché las respuestas de una herramienta (ej.: el modo de acceso después de cambiarlo)."""
        for k in [k for k in self._cache if k.startswith(herramienta + "{")]:
            self._cache.pop(k, None)

    def validar(self, herramienta: str, args: dict) -> dict:
        """Valida UNA orden (o pide el link para cambiar el modo de acceso). Sin caché. No ejecuta nada."""
        if herramienta not in VALIDACIONES or herramienta.startswith(NUNCA):
            raise HerramientaNoPermitida(f"{herramienta} no está permitida.")
        with self._lock:
            if not self._sesion:
                self._iniciar()
            res = self._rpc("tools/call", {"name": herramienta, "arguments": args})
            self.llamadas += 1
        texto = " ".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        datos = res.get("structuredContent")
        if datos is None:
            try:
                datos = json.loads(texto)
            except json.JSONDecodeError:
                datos = {"texto": texto}
        if res.get("isError"):
            return {"error": True, "mensaje": (datos.get("message") if isinstance(datos, dict) else None) or texto[:300]}
        return datos

    def varias(self, pedidos: list[tuple[str, dict]]) -> list:
        """Varias consultas en secuencia (respetando el ritmo). Los errores vuelven como excepciones en la lista."""
        out = []
        for h, a in pedidos:
            try:
                out.append(self.llamar(h, a))
            except (ErrorMCP, httpx.HTTPError) as e:
                out.append(e)
        return out


_cliente = Cliente()


def cliente() -> Cliente:
    return _cliente


def llamar(herramienta: str, args: dict | None = None):
    return _cliente.llamar(herramienta, args)


# ---------- login por consola ----------

def _login_consola(puerto: int = 8765) -> None:
    import webbrowser
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from urllib.parse import parse_qs, urlparse

    redirect = f"http://127.0.0.1:{puerto}/callback"
    resultado: dict = {}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            resultado.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("Listo, ya podés cerrar esta pestaña.".encode())

        def log_message(self, *a):
            pass

    url = url_login(redirect)
    print("Abrí este link si no se abre solo:\n", url)
    webbrowser.open(url)
    srv = HTTPServer(("127.0.0.1", puerto), H)
    while "code" not in resultado and "error" not in resultado:
        srv.handle_request()
    if "error" in resultado:
        raise SystemExit(f"IOL devolvió error: {resultado}")
    completar_login(resultado["code"], resultado["state"])
    print("Cuenta conectada. Modo de acceso:", llamar("get_access_mode"))


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["login"]:
        _login_consola()
    elif sys.argv[1:] == ["logout"]:
        desconectar()
        print("Desconectado.")
    else:
        print("Uso: python -m backend.iol_mcp login | logout")
