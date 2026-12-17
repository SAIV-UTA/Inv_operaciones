"""Modelo MILP: variables, restricciones (1)-(10), criterios Z1-Z3 y llamada a HiGHS (scipy.optimize.milp).

Numeración de restricciones del informe (sección 4.3):
  (1) demanda por área y día              (6) cierre: inventario final >= inicial
  (2) inventario con evaporación,          (7) urgencia compartida <= E por día; banco <= Q_B si está habilitado
      nivel mínimo y espacio para el relleno
  (3) cupo por relleno (v <= cupo L n)     (8) cobertura doble con fuentes S*(g)
  (4) frecuencia: <= 1 relleno cada R días (9) continuidad de la UPC: w_UPC = 0
  (5) enlaces n <= y, x <= d y             (10) mínimo de urgencia del pabellón
"""
import time

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import csr_matrix, hstack, lil_matrix

AREAS = ["UPC", "PAB", "HG"]
ESTANQUES = ["T1", "T2"]
ARCOS = {"T1": ["PAB", "UPC"], "T2": ["UPC", "HG"]}     # red sectorizada: qué áreas alcanza cada estanque


def alfa_t(P, esc):
    """Pesos AHP de áreas renormalizados sobre {PAB, HG}: los únicos que operan en Z1."""
    a = dict(zip(AREAS, P.ALPHA[esc])); s = a["PAB"] + a["HG"]
    return {"PAB": a["PAB"] / s, "HG": a["HG"] / s}


def construir(P, d, esc, logist=None, corte=None):
    """Arma el MILP de un escenario.

    d: arreglo (T, 3) con la demanda diaria de UPC, PAB y HG (instancia de diseño).
    corte: (estanque, días) en que el proveedor no rellena; se usa en la sensibilidad.
    """
    lg = logist or P.LOGIST[esc]
    T = d.shape[0]; dj = {g: d[:, i] for i, g in enumerate(AREAS)}
    pr = lg["precio"]
    c = {k: P.PRECIO[k] * pr for k in ESTANQUES}; cB = P.PRECIO_BANCO * pr; cE = P.PRECIO_URG * pr
    Vmax = lg["cupo"] * P.L_TANQUE; L = P.L_TANQUE; dl = P.DELTA
    I0 = {k: P.I0_FRAC * L for k in ESTANQUES}

    # --- índices de variables
    idx = {}
    def add(k): idx[k] = len(idx)
    for k in ESTANQUES:
        for j in ARCOS[k]:
            for t in range(T): add(("x", k, j, t))          # gas del estanque k al área j
    for j in AREAS:
        for t in range(T): add(("xb", j, t)); add(("e", j, t)); add(("w", j, t))   # banco, urgencia, déficit
    for k in ESTANQUES:
        for t in range(T): add(("I", k, t)); add(("v", k, t)); add(("n", k, t))    # inventario, volumen, relleno
    for s in ["T1", "T2", "B"]: add(("y", s))                                    # habilitación de fuentes
    n = len(idx)

    # --- cotas e integralidad
    integ = np.zeros(n); lb = np.zeros(n); ub = np.full(n, np.inf)
    for key, i in idx.items():
        if key[0] in ("n", "y"): integ[i] = 1; ub[i] = 1
        if key[0] == "e": ub[i] = P.E_URG
        if key[0] == "I": ub[i] = L; lb[i] = P.I_MIN_FRAC * L                    # (2) nivel mínimo y capacidad
        if key[0] == "w" and key[1] == "UPC": ub[i] = 0.0                        # (9) continuidad de la UPC
        if key[0] == "w" and key[1] == "PAB":                                    # (10) urgencia del pabellón
            t = key[2]; ub[i] = max(dj["PAB"][t] - min(dj["PAB"][t], P.PAB_URG * P.Q_UNIT["PAB"]), 0.0)
        if corte and key[0] == "n" and key[1] == corte[0] and key[2] in corte[1]: ub[i] = 0

    # --- restricciones
    filas, lo, hi = [], [], []
    def con(cf, l, h): filas.append(cf); lo.append(l); hi.append(h)
    for j in AREAS:
        for t in range(T):
            cf = {idx[("xb", j, t)]: 1, idx[("e", j, t)]: 1, idx[("w", j, t)]: 1}
            for k in ESTANQUES:
                if j in ARCOS[k]: cf[idx[("x", k, j, t)]] = 1
            con(cf, dj[j][t], dj[j][t])                                                   # (1)
    for k in ESTANQUES:
        for t in range(T):
            cf = {idx[("I", k, t)]: 1, idx[("v", k, t)]: -1}
            for j in ARCOS[k]: cf[idx[("x", k, j, t)]] = 1
            if t > 0: cf[idx[("I", k, t - 1)]] = -(1 - dl); con(cf, 0, 0)               # (2) balance
            else: con(cf, (1 - dl) * I0[k], (1 - dl) * I0[k])
            con({idx[("v", k, t)]: 1, idx[("n", k, t)]: -Vmax}, -np.inf, 0)               # (3)
            if t > 0: con({idx[("v", k, t)]: 1, idx[("I", k, t - 1)]: 1 - dl}, -np.inf, L)   # (2) el relleno cabe
            else: con({idx[("v", k, t)]: 1}, -np.inf, L - (1 - dl) * I0[k])
            con({idx[("n", k, t)]: 1, idx[("y", k)]: -1}, -np.inf, 0)                     # (5)
            for j in ARCOS[k]:
                con({idx[("x", k, j, t)]: 1, idx[("y", k)]: -dj[j][t]}, -np.inf, 0)       # (5)
            if t + lg["R"] <= T:
                con({idx[("n", k, s)]: 1 for s in range(t, t + lg["R"])}, -np.inf, 1)     # (4)
        con({idx[("I", k, T - 1)]: 1}, I0[k], np.inf)                                     # (6)
    for t in range(T):
        con({idx[("e", j, t)]: 1 for j in AREAS}, -np.inf, P.E_URG)                       # (7) urgencia
    con({idx[("xb", j, t)]: 1 for j in AREAS for t in range(T)} | {idx[("y", "B")]: -P.Q_BANCO}, -np.inf, 0)  # (7) banco
    # (8) S*(UPC) = {T1, T2}; S*(PAB) = {T1, E} con y_E = 1
    con({idx[("y", "T1")]: 1, idx[("y", "T2")]: 1}, 2, np.inf)
    con({idx[("y", "T1")]: 1}, 2 - P.Y_URG, np.inf)

    A = lil_matrix((len(filas), n))
    for r, cf in enumerate(filas):
        for i, val in cf.items(): A[r, i] = val

    # --- criterios
    al = alfa_t(P, esc); Z = [np.zeros(n) for _ in range(3)]
    for key, i in idx.items():
        if key[0] == "w": Z[0][i] = al.get(key[1], 0.0)          # Z1: déficit ponderado (la UPC no entra)
        if key[0] == "v": Z[1][i] = c[key[1]]                    # Z2: costo
        if key[0] == "xb": Z[1][i] = cB
        if key[0] == "e": Z[1][i] = cE
        if key[0] == "y": Z[1][i] = P.F_FIJO[key[1]]
        if key[0] == "n": Z[2][i] = 1                            # Z3: número de rellenos
    return dict(A=A.tocsr(), lo=np.array(lo), hi=np.array(hi), integ=integ, lb=lb, ub=ub, Z=Z, idx=idx,
                d=dj, G=AREAS, K=ESTANQUES, arcos=ARCOS, c=c, cB=cB, cE=cE, Vmax=Vmax, R=lg["R"], I0=I0, T=T,
                esc=esc, corte=corte, precio=pr)


def resolver(M, obj, extra=(), nx=0, tl=120):
    """Resuelve min obj·x con HiGHS. nx agrega variables continuas auxiliares (p. ej., beta de Tchebycheff)."""
    A, integ, lb, ub = M["A"], M["integ"], M["lb"], M["ub"]
    if nx:
        A = hstack([A, csr_matrix((A.shape[0], nx))]).tocsr()
        integ = np.r_[integ, np.zeros(nx)]; lb = np.r_[lb, np.zeros(nx)]; ub = np.r_[ub, np.full(nx, np.inf)]
    t0 = time.time()
    r = milp(obj, constraints=[LinearConstraint(A, M["lo"], M["hi"]), *extra], integrality=integ,
             bounds=Bounds(lb, ub), options={"time_limit": tl, "mip_rel_gap": 1e-6})
    r.tiempo = time.time() - t0
    if r.status != 0:
        raise RuntimeError(f"HiGHS: {r.message}")
    return r


def zv(M, x):
    """Valores (Z1, Z2, Z3) de una solución."""
    return [float(z @ x[:len(z)]) for z in M["Z"]]


def tope(M, k, valor, rel=True):
    """Restricción Z_k <= valor (+ holgura numérica)."""
    hol = 1e-6 * max(1, abs(valor)) if rel else 1e-6
    return LinearConstraint(M["Z"][k].reshape(1, -1), -np.inf, valor + hol)


def plan_de(M, x):
    """Lo que se traspasa a la simulación: fuentes habilitadas y calendario de rellenos con sus volúmenes."""
    idx = M["idx"]
    return dict(y={s: int(round(x[idx[("y", s)]])) for s in ["T1", "T2", "B"]},
                rellenos={k: [(t, float(x[idx[("v", k, t)]])) for t in range(M["T"]) if x[idx[("n", k, t)]] > 0.5]
                          for k in M["K"]})


def resumen(M, r):
    x = r.x; idx = M["idx"]; z = zv(M, x); T = M["T"]
    dfc = {g: sum(x[idx[("w", g, t)]] for t in range(T)) for g in M["G"]}
    return dict(rellenos=int(round(z[2])), costo=z[1], Z1=z[0], def_PAB=dfc["PAB"], def_HG=dfc["HG"],
                urgencia=sum(x[idx[("e", g, t)]] for g in M["G"] for t in range(T)),
                banco=int(round(x[idx[("y", "B")]])),
                tiempo_s=r.tiempo, nodos=int(getattr(r, "mip_node_count", 0) or 0),
                brecha=float(getattr(r, "mip_gap", 0) or 0))


def dimension(M):
    return dict(variables=M["A"].shape[1], binarias=int(M["integ"].sum()), restricciones=M["A"].shape[0],
                no_nulos=M["A"].nnz)
