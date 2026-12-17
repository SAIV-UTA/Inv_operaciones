"""Análisis que combinan optimización y simulación: escenarios, evaluación, referente y sensibilidad."""
import numpy as np
import pandas as pd

from . import generador as gen
from .modelo import construir, plan_de, resumen, alfa_t, zv
from .multicriterio import lexicografico, pesos_paso2, suma_ponderada_compensatoria, frontera, barrido, tramos
from .simulacion import (simular_plan, tabla_eval, deficit_total, por_replica, ic95, wilcoxon_pareado, holm,
                         replicas_necesarias)
from .verificacion import verificar


def optimizar_escenarios(P, DISENO):
    """Las 8 optimizaciones (4 escenarios x 2 métodos) con su verificación independiente."""
    RES, MODELOS, filas = {}, {}, []
    for t, _, esc in P.TRIM:
        M = construir(P, DISENO[esc], esc); MODELOS[esc] = M
        L = lexicografico(M, pesos_paso2(P, esc)); RES[esc] = L
        for met in ("WS", "TCH"):
            s = resumen(M, L[met]); fall = verificar(P, M, L[met].x)
            filas.append(dict(escenario=esc, trimestre=t, metodo=met, **s,
                              verificacion="OK" if not fall else "; ".join(fall[:3])))
    return RES, MODELOS, pd.DataFrame(filas)


def costo_prioridad_invierno(P, MODELOS, RES):
    M = MODELOS["E2"]; a = resumen(M, RES["E2"]["WS"]); b = resumen(M, suma_ponderada_compensatoria(M, P.W_STD))
    return dict(lex_costo_MM=a["costo"] / 1e6, lex_def_PAB=a["def_PAB"], lex_def_HG=a["def_HG"],
                comp_costo_MM=b["costo"] / 1e6, comp_def_PAB=b["def_PAB"], comp_def_HG=b["def_HG"],
                ahorro_MM=(a["costo"] - b["costo"]) / 1e6,
                deficit_evitado=(b["def_PAB"] + b["def_HG"]) - (a["def_PAB"] + a["def_HG"]))


def fronteras(P, MODELOS, RES):
    FR, filas = {}, []
    for _, _, esc in P.TRIM:
        FR[esc] = frontera(MODELOS[esc], RES[esc])
        if len(FR[esc]) > 1:
            b = barrido(FR[esc]); b.insert(0, "escenario", esc); filas.append(b)
    return FR, pd.concat(filas, ignore_index=True)


def evaluar(P, MODELOS, RES, VENT, BLOQUE):
    """Evaluación Monte Carlo de los planes WS y TCH y comparación pareada por réplica (Wilcoxon + Holm)."""
    EVAL, filas, pruebas = {}, [], []
    for _, _, esc in P.TRIM:
        M = MODELOS[esc]; b = BLOQUE[esc]
        sims = {met: simular_plan(P, M, plan_de(M, RES[esc][met].x), VENT[esc]) for met in ("WS", "TCH")}
        EVAL[esc] = sims; filas += tabla_eval(esc, sims, "base", b)
        for ind, tol in (("costo", 1.0), ("def_HG", 1e-3)):            # tolerancia: 1 CLP y 0,001 m3
            r = wilcoxon_pareado(por_replica(sims["TCH"][ind], b), por_replica(sims["WS"][ind], b), tol)
            pruebas.append(dict(escenario=esc, indicador=ind, dif_WS_menos_TCH=r["dif"], p=r["p"], r_rb=r["r_rb"]))
    PR = pd.DataFrame(pruebas); PR["p_holm"] = holm(PR.p)
    prec = []
    for _, _, esc in P.TRIM:
        for met in ("WS", "TCH"):
            p = (deficit_total(EVAL[esc][met]) > 1e-6).astype(float); m, h = ic95(p, BLOQUE[esc])
            nrep, nreq = replicas_necesarias(p, BLOQUE[esc])
            prec.append(dict(escenario=esc, metodo=met, replicas=nrep, P_deficit=m, semiancho=h, replicas_para_002=nreq))
    return EVAL, pd.DataFrame(filas), PR, pd.DataFrame(prec)


def referente(P, MODELOS, VENT, BLOQUE, EVAL):
    """Referente compensatorio: ideal, nadir, precio implícito, contraste Monte Carlo y normalización alternativa."""
    filas_ref, filas_c, filas_alt, PLANES_REF = [], [], [], {}
    for _, _, esc in P.TRIM:
        M, W, b = MODELOS[esc], VENT[esc], BLOQUE[esc]; al = alfa_t(P, esc)
        rc = suma_ponderada_compensatoria(M, P.W_STD); s0 = resumen(M, rc); PLANES_REF[esc] = rc
        filas_ref.append(dict(escenario=esc, Z1_ideal=rc.ideal[0], Z1_nadir=rc.nadir[0], Z2_ideal_MM=rc.ideal[1] / 1e6,
                              Z2_nadir_MM=rc.nadir[1] / 1e6, Z3_ideal=rc.ideal[2], Z3_nadir=rc.nadir[2],
                              precio_pond=rc.precio_m3, precio_PAB=rc.precio_m3 * al["PAB"], precio_HG=rc.precio_m3 * al["HG"],
                              ref_rellenos=s0["rellenos"], ref_costo_MM=s0["costo"] / 1e6,
                              ref_def_PAB=s0["def_PAB"], ref_def_HG=s0["def_HG"]))
        s_lex = EVAL[esc]["WS"]; s_ref = simular_plan(P, M, plan_de(M, rc.x), W)
        for ind, f, tol in [("deficit_m3", deficit_total, 1e-3), ("costo_MM", lambda s: s["costo"] / 1e6, 1e-6)]:
            a, c = por_replica(f(s_lex), b), por_replica(f(s_ref), b)
            r = wilcoxon_pareado(a, c, tol)
            filas_c.append(dict(escenario=esc, indicador=ind, plan=a.mean(), referente=c.mean(), **r))
        alt = sum(al[g] * M["d"][g].sum() for g in ("PAB", "HG"))
        ra = suma_ponderada_compensatoria(M, P.W_STD, nadir_z1=alt); sa = resumen(M, ra)
        filas_alt.append(dict(escenario=esc, nadir_alt=alt, alt_def_PAB=sa["def_PAB"], alt_def_HG=sa["def_HG"],
                              alt_rellenos=sa["rellenos"], alt_costo_MM=sa["costo"] / 1e6,
                              alt_precio_PAB=ra.precio_m3 * al["PAB"], alt_precio_HG=ra.precio_m3 * al["HG"]))
    C = pd.DataFrame(filas_c); C["p_holm"] = holm(C.p)
    C["relevante"] = np.where(C.indicador == "deficit_m3", C.dif.abs() >= P.RESERVA, C.dif.abs() >= 0.01 * C.plan)
    return pd.DataFrame(filas_ref), C, pd.DataFrame(filas_alt), PLANES_REF


def suspension(P, MODELOS, RES, DISENO, VENT, BLOQUE, estanques=("T2", "T1")):
    """Suspensión de un proveedor durante los días P.DIAS_CORTE: plan sin previsión y plan reoptimizado."""
    filas, notas = [], []
    for k in estanques:
        corte = (k, P.DIAS_CORTE)
        for _, _, esc in P.TRIM:
            M = MODELOS[esc]; W = VENT[esc]
            sims = {f"{met} sin previsión": simular_plan(P, M, plan_de(M, RES[esc][met].x), W, corte=corte)
                    for met in ("WS", "TCH")}
            Mc = construir(P, DISENO[esc], esc, corte=corte)
            Lc = lexicografico(Mc, pesos_paso2(P, esc)); pc = plan_de(Mc, Lc["WS"].x)
            sims["WS reoptimizado"] = simular_plan(P, Mc, pc, W, corte=corte)
            filas += tabla_eval(esc, sims, f"Suspensión {k}", BLOQUE[esc])
            notas.append(dict(estanque=k, escenario=esc, Z1_con_corte=Lc["Z1"],
                              rellenos_T1=[t + 1 for t, _ in pc["rellenos"]["T1"]],
                              rellenos_T2=[t + 1 for t, _ in pc["rellenos"]["T2"]]))
    return pd.DataFrame(filas), pd.DataFrame(notas)


def variabilidad_y_4anios(P, MODELOS, RES, EVAL, BLOQUE):
    """sigma x 1,5 con números aleatorios comunes (misma semilla del caso base) y horizonte de 4 años con epidemias."""
    rng = np.random.default_rng(P.SEMILLA + 400)
    SIMS_ALTA = [gen.generar(P, rng, anios=1, sigma_mult=1.5) for _ in range(P.R_DIS)]
    rng = np.random.default_rng(P.SEMILLA + 600)
    SIMS_4A = [gen.generar(P, rng, anios=4, normal=False) for _ in range(P.R4_SENS)]
    filas, pareado = [], []
    for t, _, esc in P.TRIM:
        M = MODELOS[esc]; plan = {met: plan_de(M, RES[esc][met].x) for met in ("WS", "TCH")}
        Wa = gen.ventanas(P, SIMS_ALTA, t); W4 = gen.ventanas(P, SIMS_4A, t)
        sa = {met: simular_plan(P, M, plan[met], Wa) for met in plan}
        s4 = {met: simular_plan(P, M, plan[met], W4) for met in plan}
        filas += tabla_eval(esc, sa, "sigma x 1,5", len(Wa) // len(SIMS_ALTA))
        filas += tabla_eval(esc, s4, "4 años con epidemias", len(W4) // len(SIMS_4A))
        b = BLOQUE[esc]; base = EVAL[esc]["WS"]; alta = sa["WS"]
        dp = por_replica((deficit_total(alta) > 1e-6).astype(float), b) - por_replica((deficit_total(base) > 1e-6).astype(float), b)
        dd = por_replica(deficit_total(alta), b) - por_replica(deficit_total(base), b)
        (mp, hp), (md, hd) = ic95(dp), ic95(dd)
        pareado.append(dict(escenario=esc, dP_deficit=mp, dP_ic=hp, d_deficit_m3=md, d_deficit_ic=hd, replicas=len(dp)))
    return pd.DataFrame(filas), pd.DataFrame(pareado)


def sin_evaporacion(P, DISENO, VENT, BLOQUE):
    """Caso operativo delta = 0 (estanque con economizador): diseño y evaluación repetidos."""
    delta0, filas = P.DELTA, []
    try:
        P.DELTA = 0.0
        for _, _, esc in P.TRIM:
            M0 = construir(P, DISENO[esc], esc); L0 = lexicografico(M0, pesos_paso2(P, esc)); s0 = resumen(M0, L0["WS"])
            ev = tabla_eval(esc, {"WS": simular_plan(P, M0, plan_de(M0, L0["WS"].x), VENT[esc])}, "delta = 0", BLOQUE[esc])[0]
            filas.append(dict(escenario=esc, rellenos=s0["rellenos"], costo_MM=s0["costo"] / 1e6, Z1=s0["Z1"],
                              diseno_def_PAB=s0["def_PAB"], diseno_def_HG=s0["def_HG"],
                              **{"sim_" + k: ev[k] for k in ev if k.startswith(("P_", "def_", "costo_"))}))
    finally:
        P.DELTA = delta0
    return pd.DataFrame(filas)
