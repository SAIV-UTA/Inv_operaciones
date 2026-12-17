"""Verificación del modelo (Tabla 8 del informe) y validación del generador (sección 6.2)."""
import numpy as np
import pandas as pd

from . import generador as gen
from .modelo import construir, resolver, resumen, plan_de, zv
from .simulacion import simular_plan


# ----------------------------------------------------------------------------- verificación del MILP
def verificar(P, M, x, tol=1e-5):
    """Recalcula la solución día a día desde los datos, sin usar la matriz del modelo. Lista vacía = sin fallas."""
    idx = M["idx"]; g = lambda k: x[idx[k]]; T = M["T"]; L = P.L_TANQUE; dl = P.DELTA; fallas = []
    for k in M["K"]:
        inv = M["I0"][k]; ultimo = -10 ** 6
        for t in range(T):
            if (1 - dl) * inv + g(("v", k, t)) > L + 1e-4: fallas.append(f"relleno no cabe {k} día {t}")
            inv = (1 - dl) * inv + g(("v", k, t)) - sum(g(("x", k, j, t)) for j in M["arcos"][k])
            if not (P.I_MIN_FRAC * L - 1e-4 <= inv <= L + 1e-4): fallas.append(f"inventario {k} día {t}")
            if g(("v", k, t)) > M["Vmax"] + tol: fallas.append(f"cupo {k} día {t}")
            if g(("n", k, t)) > 0.5:
                if t - ultimo < M["R"]: fallas.append(f"frecuencia {k} día {t}")
                ultimo = t
            if M["corte"] and k == M["corte"][0] and t in M["corte"][1] and g(("v", k, t)) > tol:
                fallas.append("relleno en días de suspensión")
        if inv < M["I0"][k] - tol: fallas.append(f"cierre {k}")
    for t in range(T):
        for j in M["G"]:
            rec = sum(g(("x", k, j, t)) for k in M["K"] if j in M["arcos"][k]) + g(("xb", j, t)) + g(("e", j, t))
            if j == "UPC" and rec < M["d"]["UPC"][t] - 1e-4: fallas.append(f"UPC sin suministro día {t}")
        if sum(g(("e", j, t)) for j in M["G"]) > P.E_URG + tol: fallas.append(f"urgencia día {t}")
        if g(("w", "PAB", t)) > M["d"]["PAB"][t] - min(M["d"]["PAB"][t], P.PAB_URG * P.Q_UNIT["PAB"]) + tol:
            fallas.append(f"urgencia de pabellón día {t}")
    if g(("y", "T1")) + g(("y", "T2")) < 2 - tol: fallas.append("cobertura doble UPC")
    costo = sum(P.F_FIJO[s] * g(("y", s)) for s in ["T1", "T2", "B"])
    costo += sum(M["c"][k] * g(("v", k, t)) for k in M["K"] for t in range(T))
    costo += sum(M["cB"] * g(("xb", j, t)) + M["cE"] * g(("e", j, t)) for j in M["G"] for t in range(T))
    if abs(costo - zv(M, x)[1]) > 1: fallas.append("costo no coincide")
    return fallas


def prueba_infactible(P, d_diseno, esc="E2", factor=3.0):
    """Instancia infactible por construcción (UPC multiplicada): el solver debe declararla infactible."""
    d = d_diseno.copy(); d[:, 0] *= factor; M = construir(P, d, esc)
    try:
        resolver(M, M["Z"][0]); return False, "no detectada"
    except RuntimeError as err:
        return True, str(err)[:70]


def degradacion_z1(P, MODELOS, RES):
    filas = []
    for _, _, esc in P.TRIM:
        M = MODELOS[esc]; z1f = zv(M, RES[esc]["WS"].x)[0]; z1t = zv(M, RES[esc]["TCH"].x)[0]
        filas.append(dict(escenario=esc, Z1_estrella=RES[esc]["Z1"], Z1_WS=z1f, Z1_TCH=z1t,
                          degradacion=max(z1f, z1t) - RES[esc]["Z1"]))
    return pd.DataFrame(filas)


def no_dominancia(FRONTERA):
    return {esc: not any((a[0] <= b[0] and a[1] <= b[1]) and a != b for a in pts for b in pts)
            for esc, pts in FRONTERA.items()}


def correlacion_realizada(sims):
    """Correlación del consumo diario UPC-HG (desvíos de la media trimestral). rho_c = 0,6 es una carga, no esta cifra."""
    ru, rh = [], []
    for g in sims:
        m = g.groupby("trimestre")[["cons_UPC", "cons_HG"]].transform("mean")
        ru.append((g.cons_UPC - m.cons_UPC).values); rh.append((g.cons_HG - m.cons_HG).values)
    return float(np.corrcoef(np.concatenate(ru), np.concatenate(rh))[0, 1])


def traspaso(P, MODELOS, RES, DISENO):
    """Cada plan simulado en su propia ventana de diseño, frente al resultado del optimizador."""
    filas = []
    for _, _, esc in P.TRIM:
        M = MODELOS[esc]; r = resumen(M, RES[esc]["WS"])
        s = simular_plan(P, M, plan_de(M, RES[esc]["WS"].x), DISENO[esc][None])
        filas.append(dict(escenario=esc, opt_def_PAB=r["def_PAB"], opt_def_HG=r["def_HG"], opt_costo_MM=r["costo"] / 1e6,
                          sim_def_UPC=s["def_UPC"][0], sim_def_PAB=s["def_PAB"][0], sim_def_HG=s["def_HG"][0],
                          sim_costo_MM=s["costo"][0] / 1e6))
    return pd.DataFrame(filas)


def condicion_existencia(P, d, esc="E2"):
    """Condición suficiente: 4 entregas - evaporación máxima + urgencia >= UPC + pabellones de urgencia.
    Devuelve la demanda obligatoria, la holgura con el delta actual y el mayor delta que la cumple."""
    T = d.shape[0]; L = P.L_TANQUE
    oblig = d[:, 0].sum() + np.minimum(d[:, 1], P.PAB_URG * P.Q_UNIT["PAB"]).sum()
    def holgura(dl):
        V = min(P.LOGIST[esc]["cupo"] * L, L - (1 - dl) * P.I_MIN_FRAC * L)
        return 4 * V - 2 * T * dl * L + T * P.E_URG - oblig
    lo, hi = 0.0, 0.5
    for _ in range(60):
        mid = (lo + hi) / 2; lo, hi = (mid, hi) if holgura(mid) >= 0 else (lo, mid)
    return dict(demanda_obligatoria=oblig, holgura=holgura(P.DELTA), delta_max=lo)


# ----------------------------------------------------------------------------- validación del generador
def criterio1(P, R=None):
    """Consumo medio trimestral del año normal dentro de ±2 % de la base, por área."""
    m = gen.medias_trimestrales(P, R or P.R_VAL, P.SEMILLA + 100).loc[1]
    razon = (m / gen.objetivo(P)).rename(columns=lambda c: c.replace("cons_", ""))
    return razon, bool((razon.sub(1).abs() <= 0.02).all().all())


def descriptivos(P):
    """Una réplica: demanda total diaria por trimestre, autocorrelación y correlación de variaciones UPC-HG."""
    serie = gen.generar(P, np.random.default_rng(P.SEMILLA + 200), anios=1)
    desc = serie.groupby("trimestre", sort=False)["cons_total"].agg(
        media="mean", desv="std", P90=lambda s: s.quantile(.90), P95=lambda s: s.quantile(.95),
        P99=lambda s: s.quantile(.99), max="max")
    desc["CV"] = desc.desv / desc.media
    ac = serie.loc[serie.trimestre == "Mar-May", "N_UPC"].autocorr()
    corr = serie[["N_UPC", "N_HG"]].diff().dropna().corr().iloc[0, 1]
    return serie, desc, float(ac), float(corr)


def criterios_2_3(P, R=None):
    """Horizonte de 4 años: consumo anual medio (±3 % de la base) y frecuencia de epidemias y de régimen de listas."""
    R = R or P.R4_VAL; rng = np.random.default_rng(P.SEMILLA + 300)
    anuales, n_epi, n_lista = [], 0, 0
    for _ in range(R):
        g = gen.generar(P, rng, anios=4, normal=False)
        anuales += g.groupby("anio")["cons_total"].sum().tolist()
        n_epi += g.groupby("anio")["epidemia"].any().sum()
        n_lista += g.groupby("anio")["regimen_lista"].any().sum()
    base_anual = P.BASE_DIA.groupby("anio")[["PAB", "UPC", "HG"]].sum().sum(axis=1).mean()
    media = float(np.mean(anuales))
    return dict(media_sim=media, media_base=base_anual, razon=media / base_anual,
                cumple=abs(media / base_anual - 1) <= 0.03, frec_epidemia=n_epi / (4 * R), frec_lista=n_lista / (4 * R),
                P5=np.percentile(anuales, 5), P50=np.percentile(anuales, 50), P95=np.percentile(anuales, 95))


def criterio4(P):
    """Caso degenerado: sin aleatoriedad el generador reproduce la base exacta."""
    s0, cv0 = P.SIGMA.copy(), P.CV_CONSUMO; cal0 = {a: P.CALIB[a].copy() for a in P.CALIB}
    try:
        P.SIGMA.update({"UPC": 0.0, "HG": 0.0}); P.CV_CONSUMO = 0.0
        for a in P.CALIB:
            for t in P.CALIB[a]: P.CALIB[a][t] = 1.0
        g0 = gen.generar(P, np.random.default_rng(1), anios=1)
        d0 = g0.groupby("trimestre", sort=False)[["cons_UPC", "cons_HG"]].sum()
        return (d0.values / gen.objetivo(P)[["cons_UPC", "cons_HG"]].values).round(4)
    finally:
        P.SIGMA.update(s0); P.CV_CONSUMO = cv0
        for a in P.CALIB: P.CALIB[a].update(cal0[a])
