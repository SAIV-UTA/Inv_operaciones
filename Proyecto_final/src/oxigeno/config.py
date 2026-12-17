"""Carga de los datos de entrada (data/parametros.yaml y data/base_trimestral.csv).

Todos los módulos leen los parámetros desde el objeto `P` que devuelve `cargar`. `P` es mutable a propósito:
los análisis de sensibilidad cambian un parámetro (por ejemplo, P.DELTA = 0) y lo restauran después.
"""
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import yaml

RAIZ = Path(__file__).resolve().parents[2]
DATA = RAIZ / "data"


def _valor(d, clave):
    return d[clave]["valor"]


def cargar(ruta_yaml=DATA / "parametros.yaml", ruta_base=DATA / "base_trimestral.csv"):
    """Lee los datos de entrada y devuelve el espacio de parámetros P con los nombres que usa el código."""
    y = yaml.safe_load(Path(ruta_yaml).read_text(encoding="utf-8"))
    v = lambda k: _valor(y, k)
    P = SimpleNamespace()
    P.SEMILLA = v("semilla")
    P.K = dict(v("dotacion"))
    P.Q_UNIT = dict(v("consumo_unitario_m3_dia"))
    P.TRIM = [tuple(t) for t in v("trimestres")]
    P.RHO = v("autocorrelacion_diaria_rho")
    P.SIGMA = dict(v("sigma_ocupacion"))
    P.CORR_RESP = v("carga_factor_respiratorio_comun")
    P.EXPANSION = dict(v("expansion_capacidad"))
    P.EXPANSION_EPI = dict(v("expansion_capacidad_epidemia"))
    P.CV_CONSUMO = v("cv_consumo_unitario")
    P.PAB_URG = v("pabellones_urgencia")
    P.PAB_FINDE = v("actividad_electiva_fin_de_semana")
    P.PI_EPI = v("probabilidad_epidemia_anual")
    P.EPI_TRI = tuple(v("magnitud_epidemia_triangular"))
    P.F_ANUAL = tuple(v("factor_anual_normal_truncada"))
    P.P_REG_LISTA = v("probabilidad_regimen_listas")
    P.L_TANQUE = float(v("capacidad_estanque_m3"))
    P.PRECIO = dict(v("precio_granel_clp_m3"))
    P.PRECIO_BANCO = float(v("precio_banco_clp_m3"))
    P.PRECIO_URG = float(v("precio_urgencia_clp_m3"))
    P.TOMAS = dict(v("tomas_por_ramal"))
    toma = v("costo_anual_por_toma_clp")
    P.F_FIJO = {"T1": P.TOMAS["T1"] * toma / 13, "T2": P.TOMAS["T2"] * toma / 13, "B": float(v("costo_fijo_banco_clp"))}
    P.Q_BANCO = float(v("banco_m3_mes"))
    P.E_URG = float(v("urgencia_m3_dia"))
    P.RESERVA = float(v("reserva_obligatoria_m3"))
    P.I0_FRAC = v("inventario_inicial_fraccion")
    P.DELTA = v("evaporacion_diaria_delta")
    P.I_MIN_FRAC = v("nivel_minimo_fraccion")
    P.T_HOR = v("horizonte_dias")
    P.LOGIST = {e: dict(d) for e, d in v("logistica").items()}
    P.AHP_CRITERIOS = v("matriz_ahp_criterios")
    P.W_STD = tuple(v("pesos_criterios_omega"))
    P.AHP_COSTO_RELLENOS = v("matriz_ahp_costo_rellenos")
    P.W_CR2 = tuple(v("pesos_paso2"))
    P.ALPHA = {e: tuple(a) for e, a in v("pesos_areas_alpha").items()}
    P.R_VAL = v("replicas_validacion")
    P.R_DIS = v("replicas_diseno_y_evaluacion")
    P.R4_VAL = v("replicas_horizonte_4_anios")["validacion"]
    P.R4_SENS = v("replicas_horizonte_4_anios")["sensibilidad"]
    d0, d1 = v("dias_suspension_proveedor")
    P.DIAS_CORTE = tuple(range(d0 - 1, d1))          # índices 0-based de los días suspendidos
    P.Y_URG = 1                                      # la urgencia siempre se puede solicitar
    P.TABLA = pd.DataFrame([(k, _formato(d["valor"]), d["origen"]) for k, d in y.items()],
                           columns=["parametro", "valor", "origen"])
    P.BASE = pd.read_csv(ruta_base)
    return P


def _formato(x):
    if isinstance(x, dict):
        return "; ".join(f"{k}: {_formato(v)}" for k, v in x.items())
    if isinstance(x, list):
        return "[" + ", ".join(_formato(v) for v in x) + "]"
    return str(x)
