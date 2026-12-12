"""Seguimiento periódico: cada día se lee la cuenta (solo lectura), se guarda una Observacion y se compara
con el perfil declarado. Si durante un tiempo SOSTENIDO invierte distinto, se le sugiere rehacer el test
oficial de IOL y se le muestra su categoría a medida (categorias.py).

Reglas del concurso / cuidado de la API:
  - como máximo UNA lectura por usuario cada 24 h (`toca_leer`): 2 llamadas al MCP (get_portfolio + get_activities
    desde la última lectura). Nunca se envían órdenes.
  - se guarda solo la Observacion (porcentajes, rubros, niveles, fechas). Sin montos, nombres ni números de cuenta;
    la clave del archivo es un hash del id con sal (variable de entorno SEGUIMIENTO_SAL).

Cuándo se considera sostenido (para no molestar por un día raro):
  - al menos MIN_OBS lecturas con inversiones en los últimos VENTANA_DIAS días,
  - el ACUERDO (75%) apunta al mismo lado (más arriesgado / más conservador que el declarado),
  - y ese desvío viene de hace MIN_DIAS días o más.
Después de avisar, no se vuelve a avisar por AVISAR_CADA_DIAS días.
"""
from __future__ import annotations

import hashlib
import json
import os
from datetime import date, datetime, timedelta
from typing import Callable

from . import categorias, incentivos
from .catalogo import RUBROS
from .comportamiento import Observacion, observar
from .perfiles import OBJETIVOS, PERFILES, PerfilGranular, desvios, validar_perfil

CADA_DIAS = 1                 # una lectura por día por usuario
VENTANA_DIAS = 35
MIN_DIAS = 21
MIN_OBS = 4
ACUERDO = 0.75
AVISAR_CADA_DIAS = 30
MAX_OBS = 180
URL_TEST = "https://iol.invertironline.com/User/MiPerfilCliente?evaluarPerfilInversor=True"
ORDEN = {p: i for i, p in enumerate(PERFILES)}
ETIQUETA_TIPO = {"pesos": "pesos (caución y fondos)", "cer": "bonos CER", "usd": "bonos en dólares",
                 "acciones": "acciones"}

# leer(desde: 'YYYY-MM-DD', hasta: 'YYYY-MM-DD') -> (get_portfolio, get_activities)
Lector = Callable[[str, str], tuple[dict, dict]]


def clave_usuario(id_cuenta: str) -> str:
    sal = os.environ.get("SEGUIMIENTO_SAL", "")
    return hashlib.sha256(f"{sal}:{id_cuenta}".encode()).hexdigest()[:20]


# ---------- dónde se guarda ----------

class HistorialMemoria:
    def __init__(self):
        self._d: dict[str, dict] = {}

    def cargar(self, clave: str) -> dict:
        return self._d.get(clave, {"observaciones": [], "avisos": []})

    def guardar(self, clave: str, datos: dict) -> None:
        self._d[clave] = datos


class HistorialArchivo:
    """Un JSON por usuario en `carpeta` (ignorada por git)."""

    def __init__(self, carpeta: str = ".datos_usuarios"):
        self.carpeta = carpeta

    def _ruta(self, clave: str) -> str:
        return os.path.join(self.carpeta, f"{clave}.json")

    def cargar(self, clave: str) -> dict:
        try:
            with open(self._ruta(clave), encoding="utf-8") as f:
                d = json.load(f)
        except FileNotFoundError:
            return {"observaciones": [], "avisos": []}
        return {"observaciones": [Observacion.from_dict(o) for o in d.get("observaciones", [])],
                "avisos": d.get("avisos", [])}

    def guardar(self, clave: str, datos: dict) -> None:
        os.makedirs(self.carpeta, exist_ok=True)
        with open(self._ruta(clave), "w", encoding="utf-8") as f:
            json.dump({"observaciones": [o.to_dict() for o in datos["observaciones"]], "avisos": datos["avisos"]},
                      f, ensure_ascii=False)


# ---------- lectura periódica ----------

def toca_leer(obs: list[Observacion], ahora: datetime) -> bool:
    return not obs or (ahora.date() - date.fromisoformat(obs[-1].fecha)).days >= CADA_DIAS


def actualizar(clave: str, leer: Lector, snap: dict, store, ahora: datetime) -> Observacion | None:
    """Lee la cuenta si pasaron 24 h desde la última lectura. Devuelve la observación nueva o None (caché)."""
    datos = store.cargar(clave)
    obs = datos["observaciones"]
    if not toca_leer(obs, ahora):
        return None
    hoy = ahora.date().isoformat()
    # desde el día siguiente a la última lectura: así ninguna operación se cuenta dos veces
    # (por eso el job corre después del cierre del mercado, cuando ya no hay operaciones del día)
    desde = ((date.fromisoformat(obs[-1].fecha) + timedelta(days=1)) if obs
             else ahora.date() - timedelta(days=30)).isoformat()
    portfolio, actividades = leer(desde, hoy)
    o = observar(portfolio, actividades, snap, hoy)
    obs.append(o)
    datos["observaciones"] = obs[-MAX_OBS:]
    store.guardar(clave, datos)
    return o


# ---------- evaluación ----------

def direccion(o: Observacion, declarado: str, vendio_en_baja: bool = False) -> int:
    """+1 invierte más arriesgado que su perfil, −1 más conservador, 0 en línea.
    `vendio_en_baja`: vendió perdiendo en algún momento de la ventana (la señal dura toda la ventana)."""
    d = (ORDEN[o.cercano] > ORDEN[declarado]) - (ORDEN[o.cercano] < ORDEN[declarado])
    if d == 0 and (vendio_en_baja or o.ventas_en_baja) and declarado != "conservador":
        return -1                      # dice aguantar caídas pero vende cuando bajan
    return d


def _evidencia(inv: list[Observacion], declarado: str, d: int, dias: int) -> list[str]:
    u = inv[-1]
    out = [f"Hace {dias} días que tu cartera se parece más a un perfil {u.cercano} que a tu perfil {declarado}."
           if u.cercano != declarado else
           f"Hace {dias} días que vendés cuando los precios bajan, aunque tu perfil {declarado} acepta caídas."]
    tipo, dif = max(desvios(u.composicion, declarado).items(), key=lambda x: abs(x[1]))
    if abs(dif) >= 5:
        out.append(f"Tenés {u.composicion.get(tipo, 0):.0f}% en {ETIQUETA_TIPO[tipo]} y tu perfil {declarado} "
                   f"sugiere {OBJETIVOS[declarado][tipo]:.0f}%.")
    compras: dict[str, int] = {}
    for o in inv:
        for r, n in o.compras.items():
            compras[r] = compras.get(r, 0) + n
    if compras:
        r, n = max(compras.items(), key=lambda x: x[1])
        out.append(f"En este período compraste {n} {'vez' if n == 1 else 'veces'} en {RUBROS[r][1].rstrip('.')}.")
    vendidas = sorted({t for o in inv for t in o.ventas_en_baja})
    if vendidas:
        out.append(f"Vendiste {', '.join(vendidas)} por debajo de lo que pagaste: puede que las caídas te "
                   "incomoden más de lo que pensabas.")
    return out


def evaluar(obs: list[Observacion], declarado: str, snap: dict, hoy: date, avisos: list[str] = (),
            swipe: PerfilGranular | None = None) -> dict:
    """Respuesta de GET /seguimiento: {estado, direccion, dias, evidencia, avisar, sugerencia?}.

    estado: sin_datos | en_linea | observando (hay desvío pero todavía no es sostenido) | recategorizar
    """
    declarado = validar_perfil(declarado)
    inv = [o for o in obs if o.invertido and (hoy - date.fromisoformat(o.fecha)).days <= VENTANA_DIAS]
    base = {"declarado": declarado, "lecturas": len(inv), "avisar": False,
            "aviso": "Seguimiento automático de tu cartera. No es recomendación de inversión."}
    if not inv:
        return {**base, "estado": "sin_datos", "direccion": 0,
                "texto": "Todavía no tenés inversiones para comparar con tu perfil."}
    vendio = any(o.ventas_en_baja for o in inv)
    d = direccion(inv[-1], declarado, vendio)
    if d == 0:
        return {**base, "estado": "en_linea", "direccion": 0,
                "texto": f"Lo que tenés va con tu perfil {declarado}."}
    a_favor = [o for o in inv if direccion(o, declarado, vendio) == d]
    dias = (date.fromisoformat(inv[-1].fecha) - date.fromisoformat(a_favor[0].fecha)).days
    sostenido = len(inv) >= MIN_OBS and len(a_favor) / len(inv) >= ACUERDO and dias >= MIN_DIAS
    lado = "más arriesgado" if d > 0 else "más tranquilo"
    out = {**base, "direccion": d, "dias": dias, "evidencia": _evidencia(inv, declarado, d, dias)}
    if not sostenido:
        return {**out, "estado": "observando", "faltan_dias": max(0, MIN_DIAS - dias),
                "texto": f"Estás invirtiendo {lado} que tu perfil {declarado}. Lo seguimos mirando unos días."}
    ultimo = max(avisos, default=None)
    avisar = not ultimo or (hoy - date.fromisoformat(ultimo)).days >= AVISAR_CADA_DIAS
    cat = categorias.categoria(inv, declarado, snap, swipe)
    clave = "subir" if d > 0 else "bajar"
    nuevas = [e[clave] for e in cat["escalones"] if e[clave]]
    texto = (f"Hace {dias} días que invertís {lado} que tu perfil {declarado}. "
             + ("Si te sentís cómodo, volvé a hacer el test: con otro perfil se te abren más opciones."
                if d > 0 else "Volvé a hacer el test para que lo que te mostramos vaya con lo que realmente querés."))
    return {**out, "estado": "recategorizar", "avisar": avisar, "texto": texto,
            "sugerencia": {"rehacer_test": {"url": URL_TEST, "texto": "Rehacer mi test de perfil en IOL"},
                           "categoria": cat, "nuevas_opciones": nuevas}}


# ---------- todo junto (lo llama el job diario o la API) ----------

def revisar(clave: str, leer: Lector, snap: dict, store, declarado: str, ahora: datetime,
            swipe: PerfilGranular | None = None, ahorro: float = 500_000) -> dict:
    """Lee si toca, evalúa y, si avisa, lo anota. Si todavía no invirtió, devuelve el recordatorio del día."""
    nueva = actualizar(clave, leer, snap, store, ahora)
    datos = store.cargar(clave)
    obs, hoy = datos["observaciones"], ahora.date()
    r = evaluar(obs, declarado, snap, hoy, datos["avisos"], swipe)
    if r["avisar"]:
        datos["avisos"].append(hoy.isoformat())
        store.guardar(clave, datos)
    r["leyo_hoy"] = nueva is not None
    if obs and not any(o.invertido for o in obs):
        dias = (hoy - date.fromisoformat(obs[0].fecha)).days
        r["recordatorio"] = incentivos.recordatorio(dias, snap, swipe, ahorro)
    return r
