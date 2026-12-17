"""Figuras del informe (se guardan en figuras/ como PNG y PDF)."""
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np

AZUL, GRIS, ROJO = "#2F5D8A", "#8C8C8C", "#B5473A"


def _guardar(fig, carpeta, nombre):
    carpeta = Path(carpeta); carpeta.mkdir(parents=True, exist_ok=True)
    fig.savefig(carpeta / f"{nombre}.png", dpi=200, bbox_inches="tight")
    fig.savefig(carpeta / f"{nombre}.pdf", bbox_inches="tight")


def figura_trayectoria(P, serie, carpeta="figuras"):
    """Figura 1: una trayectoria simulada del año normal frente a la media diaria de la base."""
    fig, ax = plt.subplots(figsize=(10, 3.6))
    colores = {"UPC": AZUL, "HG": GRIS, "PAB": ROJO}
    for a, col in colores.items():
        ax.plot(serie.dia, serie[f"cons_{a}"], lw=0.8, color=col, label=a)
    ini = 0
    for t, d, esc in P.TRIM:
        b = P.Y1.loc[t]
        for a, col in colores.items():
            ax.hlines(b[a] / d, ini, ini + d, colors=col, linestyles="--", lw=1)
        ax.text(ini + d / 2, 2760, f"{esc} {t}", ha="center", va="top", fontsize=8.5, color="#444444")
        if ini: ax.axvline(ini, color="#dddddd", lw=0.8, zorder=0)
        ini += d
    ax.set_xlabel("Día del año (desde el 1 de marzo)"); ax.set_ylabel("Consumo (m³/día)"); ax.set_ylim(0, 2800)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.2), ncol=3, frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); _guardar(fig, carpeta, "fig1_trayectoria")
    return fig


def figura_sensibilidad(filas, carpeta="figuras"):
    """Figura 2: probabilidad de déficit por escenario y caso. filas: lista de (caso, escenario, p, ic)."""
    casos = list(dict.fromkeys(f[0] for f in filas)); escs = list(dict.fromkeys(f[1] for f in filas))
    estilo = {c: (ROJO if "sin previsión" in c else AZUL if "reoptimizado" in c else GRIS) for c in casos}
    alpha = {c: a for c, a in zip(casos, [1.0, 0.75, 0.5, 1.0, 1.0])}
    fig, ax = plt.subplots(figsize=(10, 3.8)); w = 0.8 / len(casos); x = np.arange(len(escs))
    for j, c in enumerate(casos):
        p = [next(f[2] for f in filas if f[0] == c and f[1] == e) for e in escs]
        h = [next(f[3] for f in filas if f[0] == c and f[1] == e) for e in escs]
        ax.bar(x + (j - (len(casos) - 1) / 2) * w, p, w * 0.92, yerr=h, color=estilo[c], alpha=alpha[c],
               label=c, error_kw=dict(lw=0.8, capsize=2))
    ax.set_xticks(x, escs); ax.set_ylim(0, 1.05); ax.set_ylabel("P(déficit en la ventana)")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.12), ncol=3, frameon=False, fontsize=8.5)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout(); _guardar(fig, carpeta, "fig2_sensibilidad")
    return fig
