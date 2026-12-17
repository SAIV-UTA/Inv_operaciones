"""Método multicriterio: AHP, procedimiento lexicográfico (pasos 1-3), frontera de Pareto y referente compensatorio."""
import numpy as np
import pandas as pd
from scipy.optimize import LinearConstraint

from .modelo import resolver, tope, zv

RI = {1: 0.0, 2: 0.0, 3: 0.58, 4: 0.90, 5: 1.12}       # índice aleatorio de Saaty


def ahp(matriz):
    """Vector propio principal, lambda máx. y razón de consistencia de una matriz de comparación pareada."""
    A = np.asarray(matriz, float); n = len(A)
    val, vec = np.linalg.eig(A); i = int(np.argmax(val.real))
    w = np.abs(vec[:, i].real); w = w / w.sum(); lmax = val[i].real
    ci = (lmax - n) / (n - 1) if n > 2 else 0.0
    return w, lmax, (ci / RI[n] if RI[n] else 0.0)


def pesos_paso2(P, esc):
    """(w1, w2, w3): en invierno el costo deja de ser criterio (solo desempate)."""
    return (0.0, *P.W_CR2) if esc != "E2" else (0.0, 0.0, 1.0)


def lexicografico(M, w_cr, eps=1e-4):
    """Paso 1: Z1* = min Z1. Paso 2: costo y rellenos con Z1 <= Z1*, por suma ponderada (WS) y Tchebycheff aumentado
    (TCH), normalizados con el ideal y el nadir de la tabla de pagos lexicográfica. En invierno (w2 = 0):
    min Z3 + eps Ẑ2 y los dos métodos coinciden. Paso 3: desempate por inventario (colchon)."""
    r1 = resolver(M, M["Z"][0]); z1 = zv(M, r1.x)[0]
    t1 = tope(M, 0, z1)
    pagos = []
    for k in (1, 2):
        rk = resolver(M, M["Z"][k], [t1]); zk = zv(M, rk.x)[k]
        rk2 = resolver(M, M["Z"][3 - k], [t1, tope(M, k, zk)])
        pagos.append(zv(M, rk2.x))
    pagos = np.array(pagos)
    I = np.array([z1, pagos[0][1], pagos[1][2]]); N = np.array([z1, pagos[1][1], pagos[0][2]])
    rg = np.where(N - I < 1e-6, 1.0, N - I)
    w2, w3 = w_cr[1], w_cr[2]; s = w2 + w3; w2, w3 = w2 / s, w3 / s
    if w2 == 0:
        r_ws = resolver(M, M["Z"][2] + eps * M["Z"][1] / rg[1], [t1])
        sol = colchon(M, r_ws)
        return dict(Z1=z1, ideal=I, nadir=N, WS=sol, TCH=sol, paso1=r1)
    r_ws = resolver(M, w2 * M["Z"][1] / rg[1] + w3 * M["Z"][2] / rg[2] + eps * M["Z"][1] / rg[1], [t1])
    obj_t = np.r_[eps * (M["Z"][1] / rg[1] + M["Z"][2] / rg[2]), 1.0]
    filas = [np.r_[w2 * M["Z"][1] / rg[1], -1.0], np.r_[w3 * M["Z"][2] / rg[2], -1.0]]
    cota = [w2 * I[1] / rg[1], w3 * I[2] / rg[2]]
    t1b = LinearConstraint(np.r_[M["Z"][0], 0.0].reshape(1, -1), -np.inf, z1 + 1e-6 * max(1, abs(z1)))
    r_t = resolver(M, obj_t, [t1b, LinearConstraint(np.array(filas), -np.inf, cota)], nx=1)
    return dict(Z1=z1, ideal=I, nadir=N, WS=colchon(M, r_ws), TCH=colchon(M, r_t), paso1=r1)


def colchon(M, r):
    """Paso 3: con Z1, Z2 (+1 CLP) y Z3 fijos, el plan de mayor inventario acumulado."""
    z = zv(M, r.x); n = M["A"].shape[1]
    fijar = [tope(M, 0, z[0]), LinearConstraint(M["Z"][1].reshape(1, -1), -np.inf, z[1] + 1.0), tope(M, 2, z[2], rel=False)]
    obj = np.zeros(n)
    for key, i in M["idx"].items():
        if key[0] == "I": obj[i] = -1.0
    r3 = resolver(M, obj, fijar); r3.tiempo += r.tiempo
    return r3


def frontera(M, L):
    """Frontera costo-rellenos exacta por epsilon-restricción, con Z1 fijo en Z1*."""
    t1 = tope(M, 0, L["Z1"]); puntos = []
    for k in range(int(round(L["ideal"][2])), int(round(L["nadir"][2])) + 1):
        r = resolver(M, M["Z"][1], [t1, tope(M, 2, k, rel=False)]); z = zv(M, r.x)
        if not puntos or z[1] < puntos[-1][1] - 1:
            puntos.append((int(round(z[2])), z[1]))
    return puntos


def barrido(puntos, pesos=np.round(np.arange(0.05, 1.0, 0.05), 2), eps=1e-4):
    """Punto que elige cada método para cada peso del costo w2 (w3 = 1 - w2)."""
    I2, N2 = min(p[1] for p in puntos), max(p[1] for p in puntos)
    I3, N3 = min(p[0] for p in puntos), max(p[0] for p in puntos)
    filas = []
    for w2 in pesos:
        w3 = 1 - w2
        f = lambda p: (w2 * (p[1] - I2) / (N2 - I2), w3 * (p[0] - I3) / (N3 - I3))
        ws = min(puntos, key=lambda p: sum(f(p))); tc = min(puntos, key=lambda p: max(f(p)) + eps * sum(f(p)))
        filas.append(dict(w_costo=float(w2), WS_rellenos=ws[0], TCH_rellenos=tc[0]))
    return pd.DataFrame(filas)


def tramos(df, col):
    """Rangos de peso en que un método elige cada número de rellenos."""
    out = []
    for _, g in df.groupby((df[col] != df[col].shift()).cumsum()):
        out.append((int(g[col].iloc[0]), float(g.w_costo.min()), float(g.w_costo.max())))
    return out


def fila_pagos_lexicografica(M, k):
    """Fila k de la tabla de pagos: min Z_k y, entre sus óptimos, los demás criterios en orden. Así el nadir es único
    y no depende de qué óptimo alternativo devuelva el solver."""
    orden = [k] + [j for j in range(3) if j != k]; extra = []
    for j in orden:
        r = resolver(M, M["Z"][j], extra); zj = zv(M, r.x)[j]
        extra = extra + [tope(M, j, zj)]
    return zv(M, r.x)


def suma_ponderada_compensatoria(M, w, nadir_z1=None):
    """Referente: suma ponderada de los tres criterios normalizados, sin paso lexicográfico.

    Ideal y nadir salen de la tabla de pagos lexicográfica; nadir_z1 permite una normalización alternativa de Z1.
    precio_m3 es el precio implícito de un m3 de déficit ponderado: (w1/rango1)/(w2/rango2), en CLP.
    """
    pag = np.array([fila_pagos_lexicografica(M, k) for k in range(3)])
    I = pag.diagonal().copy(); N = pag.max(0)
    if nadir_z1 is not None: I[0], N[0] = 0.0, nadir_z1
    rg = np.where(N - I < 1e-6, 1, N - I)
    r = resolver(M, sum(w[k] * M["Z"][k] / rg[k] for k in range(3)))
    r.ideal, r.nadir, r.pagos = I, N, pag
    r.precio_m3 = (w[0] / rg[0]) / (w[1] / rg[1])
    return r
