"""Base determinística, generador Monte Carlo de demanda diaria, calibración e instancias de diseño."""
import math

import numpy as np
import pandas as pd
from scipy import stats

AREAS = ("PAB", "UPC", "HG")


# ----------------------------------------------------------------------------- base determinística
def preparar_base(P):
    """Agrega a P.BASE la actividad diaria implícita y deja en P las medias del año 1 (P.Y1) y del generador (P.MU)."""
    B = P.BASE.rename(columns={f"consumo_{a}_m3": a for a in AREAS}).copy()
    dias = {t: d for t, d, _ in P.TRIM}
    B["dias"] = B.trimestre.map(dias)
    for a in AREAS:
        B[f"unid_{a}"] = B[a] / P.Q_UNIT[a] / B.dias
    B["total_dia"] = (B.PAB + B.UPC + B.HG) / B.dias
    P.BASE_DIA = B
    P.Y1 = B[B.anio == 1].set_index("trimestre")
    P.MU = {"UPC": {}, "HG": {}, "PAB": {}}
    for t, _, _ in P.TRIM:
        P.MU["UPC"][t] = P.Y1.loc[t, "unid_UPC"] / P.K["UPC"]
        P.MU["HG"][t] = P.Y1.loc[t, "unid_HG"] / P.K["HG"]
        P.MU["PAB"][t] = P.Y1.loc[t, "unid_PAB"]
    P.CALIB = {"UPC": {t: 1.0 for t, _, _ in P.TRIM}, "HG": {t: 1.0 for t, _, _ in P.TRIM}}
    return B


def chequeos_base(P):
    """Comprueba que los años 2 a 4 de la base son el año 1 con una modificación cada uno."""
    B = P.BASE_DIA; y = {a: B[B.anio == a].set_index("trimestre") for a in (1, 2, 3, 4)}
    return {
        "Año 2 / Año 1 (todas las áreas)": (y[2][list(AREAS)] / y[1][list(AREAS)]).round(4).stack().unique().tolist(),
        "Año 3: pabellones activos por día": y[3].unid_PAB.round(2).tolist(),
        "Año 4 / Año 1 en Sep-Nov (UPC, HG)": (y[4].loc["Sep-Nov", ["UPC", "HG"]] / y[1].loc["Sep-Nov", ["UPC", "HG"]]).round(4).tolist(),
        "Consumo anual por año (m3)": B.groupby("anio")[list(AREAS)].sum().sum(axis=1).round(2).tolist(),
    }


# ----------------------------------------------------------------------------- generador
def p_pabellon(P, m_total, regimen_lista=False):
    """Probabilidad de que cada pabellón electivo esté activo (día hábil, fin de semana).

    p_q = (m_q - 2) / 14,571 con fin de semana al 50 %; si el día hábil se satura (p = 1), la actividad de fin de
    semana sube hasta conservar la media. Con media 19 (E1 o régimen de listas) operan los 19 pabellones todos los días.
    """
    m = P.K["PAB"] if regimen_lista else m_total
    m_el = max(m - P.PAB_URG, 0.0) / (P.K["PAB"] - P.PAB_URG)
    p_h = min(1.0, m_el * 7 / (5 + 2 * P.PAB_FINDE))
    p_f = min(1.0, max(0.0, (7 * m_el - 5 * p_h) / 2))
    return p_h, p_f


def generar(P, rng, anios=1, normal=True, sigma_mult=1.0):
    """Registros diarios de demanda. normal=True: años sin factor anual, epidemia ni régimen de listas de espera."""
    filas = []; z = {"UPC": 0.0, "HG": 0.0}; c = 0.0; dia = 0
    for anio in range(1, anios + 1):
        if normal:
            F, epi_tri, M, lista = 1.0, None, 1.0, False
        else:
            mu_f, sd_f, lo_f, hi_f = P.F_ANUAL
            F = stats.truncnorm.rvs((lo_f - mu_f) / sd_f, (hi_f - mu_f) / sd_f, loc=mu_f, scale=sd_f, random_state=rng)
            epi_tri = rng.choice(["Jun-Ago", "Sep-Nov"]) if rng.random() < P.PI_EPI else None
            M = rng.triangular(*P.EPI_TRI) if epi_tri else 1.0
            lista = rng.random() < P.P_REG_LISTA
        for t, nd, esc in P.TRIM:
            en_epi = (t == epi_tri)
            p_h, p_f = p_pabellon(P, P.MU["PAB"][t], lista)
            for _ in range(nd):
                c = P.RHO * c + math.sqrt(1 - P.RHO ** 2) * rng.normal()
                fila = dict(anio=anio, trimestre=t, escenario=esc, dia=dia, dia_semana=dia % 7, F_anual=F,
                            epidemia=en_epi, regimen_lista=lista)
                for a in ("UPC", "HG"):
                    z[a] = P.RHO * z[a] + math.sqrt(1 - P.RHO ** 2) * rng.normal()
                    e = math.sqrt(P.CORR_RESP) * c + math.sqrt(1 - P.CORR_RESP) * z[a]
                    s = P.SIGMA[a] * sigma_mult
                    lat = P.K[a] * P.MU[a][t] * P.CALIB[a][t] * F * (M if en_epi else 1.0) * math.exp(s * e - s * s / 2)
                    cap = int(round(P.K[a] * (P.EXPANSION_EPI[a] if en_epi else P.EXPANSION[a])))
                    fila[f"K_hab_{a}"] = cap
                    fila[f"N_{a}"] = min(int(round(lat)), cap)
                habil = (dia % 7) < 5
                fila["N_PAB"] = int(P.PAB_URG + rng.binomial(P.K["PAB"] - P.PAB_URG, p_h if habil else p_f))
                for a in ("UPC", "HG", "PAB"):
                    q = P.Q_UNIT[a] * rng.lognormal(-P.CV_CONSUMO ** 2 / 2, P.CV_CONSUMO)
                    fila[f"q_{a}"] = q
                    fila[f"cons_{a}"] = fila[f"N_{a}"] * q * (F if a == "PAB" else 1.0)
                fila["cons_total"] = fila["cons_UPC"] + fila["cons_HG"] + fila["cons_PAB"]
                filas.append(fila); dia += 1
    return pd.DataFrame(filas)


# ----------------------------------------------------------------------------- calibración
def medias_trimestrales(P, R, seed, **kw):
    rng = np.random.default_rng(seed); acc = []
    for _ in range(R):
        g = generar(P, rng, **kw)
        acc.append(g.groupby(["anio", "trimestre"])[["cons_PAB", "cons_UPC", "cons_HG"]].sum())
    return pd.concat(acc).groupby(level=[0, 1]).mean()


def objetivo(P):
    return P.Y1[list(AREAS)].rename(columns=lambda c: f"cons_{c}")


def calibrar(P, iteraciones=3, R=80):
    """Punto fijo sobre los factores c_a,q para que la media simulada de UPC y HG iguale la base (año 1)."""
    obj = objetivo(P); hist = []
    for it in range(iteraciones):
        m = medias_trimestrales(P, R, P.SEMILLA + it).loc[1]
        for a in ("UPC", "HG"):
            for t, _, _ in P.TRIM:
                P.CALIB[a][t] *= obj.loc[t, f"cons_{a}"] / m.loc[t, f"cons_{a}"]
        hist.append({"iteracion": it + 1,
                     "UPC": np.round((m.cons_UPC / obj.cons_UPC).values, 4).tolist(),
                     "HG": np.round((m.cons_HG / obj.cons_HG).values, 4).tolist()})
    return hist


# ----------------------------------------------------------------------------- ventanas e instancias de diseño
def ventanas(P, sims, trimestre):
    """Todas las ventanas de T_HOR días contenidas en el trimestre: arreglo (n, T, 3) en orden UPC, PAB, HG."""
    out = []
    for s in sims:
        x = s[s.trimestre == trimestre][["cons_UPC", "cons_PAB", "cons_HG"]].to_numpy()
        for i in range(len(x) - P.T_HOR + 1):
            out.append(x[i:i + P.T_HOR])
    return np.array(out)


def instancias_diseno(P, sims):
    """La instancia de diseño de cada escenario es la ventana cuyo total está más cerca del percentil 95."""
    DISENO, VENT, BLOQUE, filas = {}, {}, {}, []
    for t, _, esc in P.TRIM:
        W = ventanas(P, sims, t); VENT[esc] = W; BLOQUE[esc] = len(W) // len(sims)
        tot = W.sum(axis=(1, 2)); p95 = np.percentile(tot, 95)
        k = int(np.argmin(np.abs(tot - p95))); DISENO[esc] = W[k]
        filas.append(dict(escenario=esc, trimestre=t, ventanas=len(W), media_28d=tot.mean(), P95_28d=p95,
                          UPC_dia=W[k][:, 0].mean(), PAB_dia=W[k][:, 1].mean(), HG_dia=W[k][:, 2].mean()))
    return DISENO, VENT, BLOQUE, pd.DataFrame(filas)
