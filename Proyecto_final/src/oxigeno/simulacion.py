"""Evaluación Monte Carlo de un plan fijo con una regla diaria de prioridad, y estadística de comparación.

La simulación mide una heurística: del plan solo traspasa las fuentes habilitadas y el calendario de rellenos;
la asignación diaria del optimizador se reemplaza por la regla de prioridad clínica.
"""
import math

import numpy as np
import pandas as pd
from scipy import stats

from .modelo import AREAS


def simular_plan(P, M, plan, W, corte=None):
    """Simula el plan en cada ventana de W (n, T, 3). Devuelve arreglos por ventana."""
    T = W.shape[1]; esc = M["esc"]; al = dict(zip(AREAS, P.ALPHA[esc]))
    pr = P.LOGIST[esc]["precio"]; c = {k: P.PRECIO[k] * pr for k in ("T1", "T2")}
    cB = P.PRECIO_BANCO * pr; cE = P.PRECIO_URG * pr
    L = P.L_TANQUE; dl = P.DELTA; imin = P.I_MIN_FRAC * L
    entrega = {k: dict((int(t), v) for t, v in plan["rellenos"][k]) for k in ("T1", "T2")}
    fijo = sum(P.F_FIJO[s] * plan["y"][s] for s in ("T1", "T2", "B"))
    orden = sorted(["PAB", "HG"], key=lambda g: -al[g])
    n = W.shape[0]; out = {k: np.zeros(n) for k in ("def_UPC", "def_PAB", "def_HG", "costo", "urgencia", "inv_final")}
    for i in range(n):
        I = {k: P.I0_FRAC * L if plan["y"][k] else 0.0 for k in ("T1", "T2")}
        banco = P.Q_BANCO if plan["y"]["B"] else 0.0; costo = fijo; urg = 0.0
        dfc = {"UPC": 0.0, "PAB": 0.0, "HG": 0.0}
        for t in range(T):
            for k in ("T1", "T2"):                       # evaporación y relleno, limitado por el espacio libre
                I[k] *= (1 - dl)
                v = entrega[k].get(t, 0.0)
                if corte and k == corte[0] and t in corte[1]: v = 0.0
                v = min(v, L - I[k]); I[k] += v; costo += c[k] * v
            e_disp = [P.E_URG]

            def atender(cant, tanques):
                nonlocal banco, costo, urg
                for k in tanques:                          # solo el gas sobre el nivel mínimo
                    s = min(cant, max(I[k] - imin, 0.0)); I[k] -= s; cant -= s
                s = min(cant, banco); banco -= s; cant -= s; costo += cB * s
                s = min(cant, e_disp[0]); e_disp[0] -= s; cant -= s; costo += cE * s; urg += s
                return cant

            dU, dP, dH = W[i, t]
            dfc["UPC"] += atender(dU, ("T1", "T2"))                     # 1) UPC: T1 primero (T2 es el único que alcanza a HG)
            urgP = min(dP, P.PAB_URG * P.Q_UNIT["PAB"])
            dfc["PAB"] += atender(urgP, ("T1",))                         # 2) pabellones de urgencia
            resto = {"PAB": dP - urgP, "HG": dH}
            for g in orden:                                              # 3) pabellón electivo y HG en orden de alfa
                dfc[g] += atender(resto[g], ("T1",) if g == "PAB" else ("T2",))
        out["def_UPC"][i], out["def_PAB"][i], out["def_HG"][i] = dfc["UPC"], dfc["PAB"], dfc["HG"]
        out["costo"][i], out["urgencia"][i], out["inv_final"][i] = costo, urg, I["T1"] + I["T2"]
    return out


def deficit_total(s):
    return s["def_UPC"] + s["def_PAB"] + s["def_HG"]


# ----------------------------------------------------------------------------- estadística
def por_replica(x, b):
    """Medias por réplica anual: las ventanas de una misma réplica se solapan y no son independientes."""
    x = np.asarray(x, float); return x[: len(x) // b * b].reshape(-1, b).mean(axis=1)


def ic95(x, bloque=1):
    """Media e IC 95 % (t de Student) con las medias por réplica."""
    x = np.asarray(x, float); m = x.mean(); b = por_replica(x, bloque)
    h = stats.t.ppf(0.975, len(b) - 1) * b.std(ddof=1) / math.sqrt(len(b)) if len(b) > 1 else 0.0
    return m, h


def tabla_eval(esc, sims, etiqueta, bloque):
    """Indicadores por método: P(déficit), P(déficit en UPC), déficit esperado por área y costo, con IC 95 %."""
    filas = []
    for met, s in sims.items():
        tot = deficit_total(s)
        fila = dict(escenario=esc, caso=etiqueta, metodo=met, ventanas=len(tot), replicas=len(tot) // bloque)
        for nombre, arr in [("P_deficit", (tot > 1e-6).astype(float)), ("P_def_UPC", (s["def_UPC"] > 1e-6).astype(float)),
                            ("def_PAB", s["def_PAB"]), ("def_HG", s["def_HG"]), ("costo_MM", s["costo"] / 1e6)]:
            m, h = ic95(arr, bloque); fila[nombre] = m; fila[nombre + "_ic"] = h
        filas.append(fila)
    return filas


def wilcoxon_pareado(a, b, tol):
    """Wilcoxon pareado sobre medias por réplica (b - a). Diferencias bajo tol se tratan como cero.
    Devuelve diferencia media, IC 95 %, estadístico W, p y efecto rango-biserial."""
    d = np.asarray(b) - np.asarray(a)
    m, h = ic95(d)
    if np.all(np.abs(d) <= tol):
        return dict(dif=m, ic95=h, W=np.nan, p=1.0, r_rb=0.0)
    res = stats.wilcoxon(b, a); dn = d[np.abs(d) > tol]
    rk = stats.rankdata(np.abs(dn)); r = (rk[dn > 0].sum() - rk[dn < 0].sum()) / rk.sum()
    return dict(dif=m, ic95=h, W=res.statistic, p=res.pvalue, r_rb=r)


def holm(p):
    """Valores p ajustados por Holm-Bonferroni."""
    p = np.asarray(p, float); o = np.argsort(p); ph = np.empty(len(p)); acc = 0.0
    for i, j in enumerate(o):
        acc = max(acc, min(1.0, (len(p) - i) * p[j])); ph[j] = acc
    return ph


def replicas_necesarias(x, bloque, semiancho=0.02):
    b = por_replica(x, bloque); sd = b.std(ddof=1)
    return len(b), (math.ceil((1.96 * sd / semiancho) ** 2) if sd > 0 else 2)


def formato_eval(df):
    """Tabla legible: media ± IC."""
    out = df[["escenario", "caso", "metodo", "ventanas", "replicas"]].copy()
    for c, f in [("P_deficit", "{:.3f} ± {:.3f}"), ("P_def_UPC", "{:.3f} ± {:.3f}"), ("def_PAB", "{:,.0f} ± {:,.0f}"),
                 ("def_HG", "{:,.0f} ± {:,.0f}"), ("costo_MM", "{:.2f} ± {:.2f}")]:
        out[c] = [f.format(m, h) for m, h in zip(df[c], df[c + "_ic"])]
    return out
