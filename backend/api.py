"""API del Copiloto (FastAPI). Solo consulta y arma respuestas con la lógica de backend/: no opera ni deposita.

Correr:  uvicorn backend.api:app --reload      → http://127.0.0.1:8000  (la web)  ·  /docs (la API)

Datos:
  - Con la cuenta de IOL conectada (botón en la web o `python -m backend.iol_mcp login`): todo en vivo desde el MCP
    de IOL (mercado.get_snapshot) y la cartera real (cuenta.resumen). Solo herramientas de lectura.
  - Sin conectar: el snapshot de ejemplo con datos reales del MCP (backend/datos/snapshot_ejemplo.json).
El snapshot se cachea SNAP_SEGUNDOS; cada herramienta del MCP tiene además su propia caché (iol_mcp.TTL).
"""
from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime
from typing import Literal

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel, Field

from . import (categorias, cuenta, demo, impacto, incentivos, iol_mcp, mercado, noticias, opciones, primer_paso, seguimiento,
               simulacion, simular, swipe)
from .perfiles import CARTERAS_EJEMPLO, PERFILES, PerfilGranular

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND = os.path.join(RAIZ, "frontend", "index.html")
SNAP_SEGUNDOS = 300
AVISO = "Información de mercado según el perfil elegido. No es recomendación de inversión."

app = FastAPI(title="Copiloto Inversor", version="0.2",
              description="Información de mercado según tu perfil, con datos del MCP de IOL (solo lectura). "
                          "No es recomendación de inversión.")
_cache: dict = {"t": 0.0, "snap": None, "fuente": None, "error": None, "actualizando": False}
_lock = threading.Lock()


def _ejemplo() -> dict:
    with open(mercado.EJEMPLO, encoding="utf-8") as f:
        return json.load(f)


def _refrescar() -> None:
    """Arma el snapshot en vivo desde el MCP (tarda: el MCP atiende de a una llamada). Corre en segundo plano."""
    s, fuente, error = None, None, None
    try:
        s, fuente = mercado.get_snapshot(), "en vivo (MCP de IOL)"
    except iol_mcp.SinConexion as e:
        error = str(e)
    except (iol_mcp.ErrorMCP, httpx.HTTPError, KeyError, ValueError) as e:
        error = f"El MCP no respondió bien ({type(e).__name__}: {e})"
    except Exception as e:  # que un error en segundo plano nunca deje la app trabada en "actualizando"
        error = f"Error armando el snapshot ({type(e).__name__}: {e})"
    with _lock:
        if s is not None:
            _cache.update(t=time.time(), snap=s, fuente=fuente)
        _cache.update(error=error, actualizando=False)


def snap() -> dict:
    """Nunca bloquea esperando al MCP: devuelve el último snapshot que haya (en vivo, guardado o de ejemplo)
    y, si está vencido y la cuenta está conectada, lo actualiza en segundo plano."""
    with _lock:
        vencido = _cache["snap"] is None or time.time() - _cache["t"] >= SNAP_SEGUNDOS
        if not iol_mcp.conectado():
            if vencido or _cache["fuente"] != "snapshot de ejemplo (datos reales del MCP del 12/12)":
                _cache.update(t=time.time(), snap=_ejemplo(), fuente="snapshot de ejemplo (datos reales del MCP del 12/12)",
                              error=None)
            return _cache["snap"]
        if _cache["snap"] is None:
            g = mercado.ultimo_guardado()
            _cache.update(t=0.0, snap=g or _ejemplo(),
                          fuente="último dato guardado del MCP (actualizando…)" if g else
                          "snapshot de ejemplo (actualizando desde el MCP…)")
        if vencido and not _cache["actualizando"]:
            _cache["actualizando"] = True
            threading.Thread(target=_refrescar, daemon=True).start()
        return _cache["snap"]


def _invalidar():
    with _lock:
        _cache.update(t=0.0, snap=None)


Perfil = Literal["conservador", "moderado", "agresivo"]
Respuesta = Literal["si", "no", "no_entiendo"]


class ConRespuestas(BaseModel):
    respuestas: dict[str, Respuesta] = Field(default_factory=dict, description="ticker → si | no | no_entiendo")


class PrimerPaso(ConRespuestas):
    ahorro: float = Field(500_000, gt=0)
    dias: int = Field(0, ge=0, description="días desde que abrió la cuenta")


class SeguimientoDemo(ConRespuestas):
    perfil: Perfil = "conservador"
    caso: Literal[tuple(demo.CASOS)] = "tecnologia"          # type: ignore[valid-type]
    semanas: int = Field(4, ge=1, le=12)


class SeguimientoReal(ConRespuestas):
    perfil: Perfil = "conservador"


def _swipe(respuestas: dict) -> PerfilGranular | None:
    return swipe.perfil_desde_respuestas(respuestas, snap()) if respuestas else None


# ---------- web y conexión con IOL ----------

@app.get("/", include_in_schema=False)
def web():
    return FileResponse(FRONTEND)


@app.get("/auth/iol", include_in_schema=False)
def auth_iol(request: Request):
    """Lleva al login de IOL (OAuth). IOL pide el modo de acceso: elegí 'solo lectura'."""
    return RedirectResponse(iol_mcp.url_login(str(request.url_for("auth_callback"))))


@app.get("/auth/callback", include_in_schema=False)
def auth_callback(code: str | None = None, state: str | None = None, error: str | None = None):
    if error or not code or not state:
        return RedirectResponse(f"/?conexion=error&motivo={error or 'cancelado'}")
    try:
        iol_mcp.completar_login(code, state)
    except (iol_mcp.ErrorMCP, httpx.HTTPError) as e:
        return RedirectResponse(f"/?conexion=error&motivo={type(e).__name__}")
    _invalidar()
    return RedirectResponse("/?conexion=ok")


@app.post("/auth/salir")
def auth_salir():
    iol_mcp.desconectar()
    _invalidar()
    return {"ok": True}


@app.get("/api/salud")
def salud():
    s = snap()
    return {"ok": True, "asof": s.get("asof"), "perfiles": PERFILES, "fuente": _cache["fuente"],
            "actualizando": _cache["actualizando"],
            "conectada": iol_mcp.conectado(), "error": _cache["error"], "llamadas_mcp": iol_mcp.cliente().llamadas,
            "fuentes": s.get("fuentes", {})}


@app.get("/api/cuenta")
def get_cuenta():
    if not iol_mcp.conectado():
        return {"conectada": False}
    r = cuenta.resumen(snap())
    r.pop("cartera")
    return r


# ---------- pantallas ----------

def _cartera(perfil: str, origen: str):
    """La cartera real si está conectada y tiene plata; si no, la de ejemplo del perfil."""
    if origen == "cuenta" and iol_mcp.conectado():
        r = cuenta.resumen(snap())
        if r["cartera"]:
            return r["cartera"], "tu cuenta de IOL"
    return CARTERAS_EJEMPLO[perfil], "cartera de ejemplo"


@app.get("/api/inicio")
def get_inicio(perfil: Perfil = "moderado", origen: Literal["cuenta", "ejemplo"] = "cuenta"):
    c, de = _cartera(perfil, origen)
    return {**impacto.inicio(snap(), perfil, c), "origen": de}


@app.get("/api/noticias")
def get_noticias(perfil: Perfil = "moderado", origen: Literal["cuenta", "ejemplo"] = "cuenta"):
    """Noticias del día de IOL Research, ordenadas por cuánto tocan TU cartera y TU perfil."""
    c, de = _cartera(perfil, origen)
    pos = None
    if de == "tu cuenta de IOL":
        pos = cuenta.resumen(snap())["posiciones"]
    return {**noticias.del_dia(noticias.ultimo(), c, perfil, pos), "origen": de}


@app.get("/api/explorar")
def get_explorar(perfil: Perfil = "moderado", riesgoso: bool = False, monto: float = 1_000_000):
    return opciones.explorar(perfil, snap(), monto, riesgoso)


@app.post("/api/swipe")
def post_swipe(body: ConRespuestas):
    """La próxima tarjeta del swipe; cuando termina, el resumen del mapa."""
    s = snap()
    c = swipe.siguiente(s, body.respuestas)
    if c:
        return {"tarjeta": c, "fin": False}
    p = swipe.perfil_desde_respuestas(body.respuestas, s)
    return {"tarjeta": None, "fin": True, "resumen": swipe.resumen(p, s)}


@app.post("/api/primer-paso")
def post_primer_paso(body: PrimerPaso):
    s = snap()
    p = _swipe(body.respuestas) or swipe.perfil_desde_respuestas({}, s)
    r = primer_paso.primer_paso(p, s, body.ahorro, dias=body.dias)
    if iol_mcp.conectado():
        c = cuenta.resumen(s)
        r["cuenta"] = {"sin_deposito": c["sin_deposito"], "sin_inversiones": c["sin_inversiones"], "saldo": c["saldo"]}
        tipos = {p["tipo"] for p in c["posiciones"]}
        r["incentivos"] = [incentivos.misiones(_swipe(body.respuestas), not c["sin_deposito"], not c["sin_inversiones"],
                                               len(tipos)) | {"aviso": i["aviso"]} if i["id"] == "misiones" else i
                           for i in r["incentivos"]]
    return r


@app.post("/api/incentivos")
def post_incentivos(body: PrimerPaso):
    return incentivos.todos(snap(), _swipe(body.respuestas), body.ahorro, body.dias)


@app.get("/api/seguimiento/casos")
def get_casos():
    return {k: v["nombre"] for k, v in demo.CASOS.items()}


@app.post("/api/seguimiento/demo")
def post_seguimiento_demo(body: SeguimientoDemo):
    """Simula N semanas del job diario con una cartera de ejemplo."""
    s = snap()
    r = demo.simular(body.perfil, body.caso, body.semanas, s, _swipe(body.respuestas))
    if "sugerencia" not in r and r["estado"] != "sin_datos":
        from .comportamiento import observar
        port, act = demo._respuestas(demo.CASOS[body.caso], 0)
        r["categoria"] = categorias.categoria([observar(port, act, s, datetime.now().date().isoformat())],
                                              body.perfil, s, _swipe(body.respuestas))
    return r


@app.post("/api/seguimiento")
def post_seguimiento(body: SeguimientoReal):
    """Seguimiento con la cuenta real: lee (máx. 1 vez por día), guarda la Observacion y evalúa."""
    if not iol_mcp.conectado():
        return JSONResponse(status_code=409, content={"detail": "Conectá tu cuenta de IOL para ver tu seguimiento."})
    s = snap()
    clave = seguimiento.clave_usuario((iol_mcp._leer("token.json") or {}).get("client_id", "cuenta"))
    store = seguimiento.HistorialArchivo(os.path.join(RAIZ, ".datos_usuarios"))
    sw = _swipe(body.respuestas)
    r = seguimiento.revisar(clave, cuenta.leer, s, store, body.perfil, datetime.now(), sw)
    obs = store.cargar(clave)["observaciones"]
    if "sugerencia" not in r and any(o.invertido for o in obs):
        r["categoria"] = categorias.categoria(obs, body.perfil, s, sw)
    r["linea"] = [{"fecha": o.fecha, "estado": "con inversiones" if o.invertido else "sin inversiones",
                   "avisar": False, "recordatorio": None} for o in obs[-12:]]
    r["caso"] = "Tu cuenta de IOL"
    return r


class Tenencia(BaseModel):
    ticker: str = Field(..., pattern=r"^[A-Za-z0-9]{2,12}$")
    monto: float = Field(..., gt=0, le=1e12)


class MisInversiones(BaseModel):
    posiciones: list[Tenencia] | None = Field(None, max_length=12,
                                              description="Vacío: tu cuenta real. Con datos: una cartera de prueba.")


@app.post("/api/mis-inversiones")
def post_mis_inversiones(body: MisInversiones):
    """Qué pasa con cada cosa que tenés y cuánto le pega a tu cartera (tarjetas + escenarios)."""
    from . import mis_inversiones
    s = snap()
    cli = iol_mcp.cliente() if iol_mcp.conectado() else None
    if body.posiciones:
        pos = [{"ticker": p.ticker.upper(), "valor": p.monto} for p in body.posiciones]
        extra = mis_inversiones.enriquecer([p["ticker"] for p in pos], s, cli)
        return mis_inversiones.analizar(pos, 0, 0, s, extra, origen="cartera de prueba")
    if not cli:
        return JSONResponse(status_code=409, content={"detail": "Conectá tu cuenta de IOL o armá una cartera de prueba."})
    c = cuenta.resumen(s)
    pos = [{"ticker": p["ticker"], "valor": p["valor"]} for p in c["posiciones"]]
    saldo_ars = min(c["saldo"], c.get("saldo_ars", c["saldo"]))
    extra = mis_inversiones.enriquecer([p["ticker"] for p in pos], s, cli)
    return mis_inversiones.analizar(pos, saldo_ars, max(0.0, c["saldo"] - saldo_ars), s, extra)


@app.get("/api/plan")
def get_plan(perfil: Perfil = "moderado"):
    """Si seguís las recomendaciones de la web con el saldo REAL de tu cuenta (leído por el MCP), ¿cuánto ganarías?
    Usa la simulación oficial de IOL para los bonos. No envía órdenes."""
    from . import plan as plan_mod
    if not iol_mcp.conectado():
        return JSONResponse(status_code=409, content={"detail": "Conectá tu cuenta de IOL: el plan usa tu saldo real."})
    s = snap()
    c = cuenta.resumen(s)
    saldo_ars = min(c["saldo"], c.get("saldo_ars", c["saldo"]))
    saldo_usd = max(0.0, c["saldo"] - saldo_ars) / s["mep"]
    if saldo_ars + saldo_usd <= 0:
        return JSONResponse(status_code=409, content={"detail": "Tu cuenta no tiene saldo para simular."})
    p = plan_mod.armar(perfil, saldo_ars, saldo_usd, s, iol_mcp.cliente())
    r = plan_mod.para_web(p, plan_mod.proyectar(p, s))
    r["origen"] = "saldo de tu cuenta de IOL (MCP get_portfolio)"
    r["tiene_inversiones"] = bool(c["posiciones"])
    return r


# ---------- prueba real con la plata ficticia (las órdenes las confirma la persona en IOL) ----------

def _modo() -> str:
    c = iol_mcp.cliente()
    c.olvidar("get_access_mode")
    m = c.llamar("get_access_mode")
    return m if isinstance(m, str) else (m.get("mode") or m.get("access_mode") or str(m))


def _registro_o_409():
    from . import ejecucion
    if not iol_mcp.conectado():
        return None, JSONResponse(status_code=409, content={"detail": "Conectá tu cuenta de IOL."})
    return ejecucion.cargar(), None


@app.get("/api/ejecucion")
def get_ejecucion():
    from . import ejecucion
    reg, err = _registro_o_409()
    if err:
        return err
    s = snap()
    if reg:
        return {"modo": _modo(), "registro": ejecucion.para_web(reg), "propuesta": None}
    c = cuenta.resumen(s)
    saldo_ars = min(c["saldo"], c.get("saldo_ars", c["saldo"]))
    saldo_usd = max(0.0, c["saldo"] - saldo_ars) / s["mep"]
    return {"modo": _modo(), "registro": None,
            "propuesta": ejecucion.para_web(ejecucion.armar(saldo_ars, saldo_usd, s))}


@app.post("/api/ejecucion/crear")
def post_ejecucion_crear():
    """Fija el plan de las 3 carteras con el saldo de ahora (no envía nada)."""
    from . import ejecucion
    reg, err = _registro_o_409()
    if err:
        return err
    if reg:
        return JSONResponse(status_code=409, content={"detail": "Ya hay una prueba en curso. Reiniciala para armar otra."})
    s = snap()
    c = cuenta.resumen(s)
    saldo_ars = min(c["saldo"], c.get("saldo_ars", c["saldo"]))
    saldo_usd = max(0.0, c["saldo"] - saldo_ars) / s["mep"]
    reg = ejecucion.armar(saldo_ars, saldo_usd, s)
    ejecucion.guardar(reg)
    return ejecucion.para_web(reg)


class ValidarCartera(BaseModel):
    cartera: Perfil | None = None


@app.post("/api/ejecucion/validar")
def post_ejecucion_validar(body: ValidarCartera):
    """La persona apretó 'Ejecutar': se valida cada orden pendiente con el MCP. En modo 'confirmar operaciones'
    IOL devuelve un link por orden y la persona confirma en IOL. La app nunca ejecuta."""
    from . import ejecucion
    reg, err = _registro_o_409()
    if err:
        return err
    if not reg:
        return JSONResponse(status_code=409, content={"detail": "Primero armá el plan."})
    modo = _modo()
    if "read" in modo.lower():
        return JSONResponse(status_code=409, content={"detail": "Tu conexión está en solo lectura: cambiá el modo a "
                                                                "'confirmar operaciones' para recibir los links."})
    hechas = ejecucion.validar(reg, iol_mcp.cliente(), body.cartera)
    ejecucion.guardar(reg)
    return {"modo": modo, "validadas": hechas, "registro": ejecucion.para_web(reg)}


class Confirmada(BaseModel):
    id: str


@app.post("/api/ejecucion/confirmada")
def post_ejecucion_confirmada(body: Confirmada):
    from . import ejecucion
    reg, err = _registro_o_409()
    if err:
        return err
    if not reg or not ejecucion.marcar_confirmada(reg, body.id, snap()):
        return JSONResponse(status_code=404, content={"detail": "No encontré esa orden (o ya estaba confirmada)."})
    ejecucion.guardar(reg)
    return ejecucion.para_web(reg)


@app.get("/api/ejecucion/resultados")
def get_ejecucion_resultados():
    from . import ejecucion
    reg, err = _registro_o_409()
    if err:
        return err
    if not reg:
        return JSONResponse(status_code=409, content={"detail": "Todavía no hay una prueba en curso."})
    _invalidar()                                       # precios frescos (respetando la caché de cada herramienta)
    s = snap()
    r = ejecucion.resultados(reg, s)
    c = cuenta.resumen(s)
    r["cuenta"] = {"total": c["total"], "saldo": c["saldo"], "invertido": c["invertido"],
                   "posiciones": c["posiciones"]}
    return r


@app.post("/api/ejecucion/reiniciar")
def post_ejecucion_reiniciar():
    from . import ejecucion
    try:
        os.remove(ejecucion.ARCHIVO)
    except FileNotFoundError:
        pass
    return {"ok": True}


@app.get("/api/modo/link")
def get_modo_link():
    """Link de IOL para cambiar el modo de acceso de ESTA conexión (lo cambia la persona en IOL)."""
    if not iol_mcp.conectado():
        return JSONResponse(status_code=409, content={"detail": "Conectá tu cuenta de IOL."})
    r = iol_mcp.cliente().validar("update_access_mode", {})
    url = next((v for v in (r.values() if isinstance(r, dict) else []) if isinstance(v, str) and v.startswith("http")), None)
    if not url:
        return JSONResponse(status_code=502, content={"detail": f"IOL no devolvió un link: {str(r)[:200]}"})
    return {"url": url, "modo": _modo()}


@app.get("/api/simulacion")
def get_simulacion(perfil: Perfil = "moderado", meses: int = 6, monto: float = 1_000_000):
    """¿Qué habría pasado si hace `meses` meses seguías las recomendaciones de la API? (datos del MCP, sin mirar
    el futuro). Calcula los 3 perfiles para comparar y destaca el pedido."""
    if not iol_mcp.conectado():
        return JSONResponse(status_code=409, content={"detail": "Conectá tu cuenta de IOL: la simulación usa el "
                                                                "historial de precios del MCP."})
    if not 1 <= meses <= 12 or monto <= 0:
        return JSONResponse(status_code=422, content={"detail": "meses entre 1 y 12 y monto positivo"})
    hoy = datetime.now().date()
    try:
        ipc = mercado.ipc_serie()
    except httpx.HTTPError:
        ipc = []
    datos = simulacion.datos_desde_mcp(iol_mcp.cliente(), meses, hoy, ipc)
    return simulacion.correr(perfil, meses, monto, datos, hoy)


@app.get("/api/simular")
def get_simular(ticker: str, monto: float = 100_000, moneda: Literal["ARS", "USD_MEP", "USD_CCL"] = "ARS"):
    """Tarjeta "cuánto ganás y cuándo" de un bono, con el cálculo de IOL (simulate_fixed_income_by_amount).
    No compra nada. Necesita la cuenta conectada."""
    if monto <= 0:
        return JSONResponse(status_code=422, content={"detail": "monto positivo"})
    return {**simular.simular_bono(ticker.upper(), monto, moneda), "aviso": AVISO}


# ---------- errores ----------

@app.exception_handler(ValueError)
def valor_invalido(_, exc: ValueError):
    return JSONResponse(status_code=422, content={"detail": str(exc)})


@app.exception_handler(iol_mcp.SinConexion)
def sin_conexion(_, exc):
    _invalidar()
    return JSONResponse(status_code=401, content={"detail": str(exc)})


@app.exception_handler(iol_mcp.HerramientaNoPermitida)
def no_permitida(_, exc):
    return JSONResponse(status_code=403, content={"detail": str(exc)})


@app.exception_handler(iol_mcp.ErrorMCP)
def error_mcp(_, exc):
    return JSONResponse(status_code=502, content={"detail": f"El MCP de IOL respondió con error: {exc}"})
