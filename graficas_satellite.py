"""Gràfiques per a les preguntes d'investigació (PI1-PI3) del domini Satellite.

Ús:  python graficas_satellite.py [resultados.csv]
Genera les figures en PDF (per a LaTeX) i PNG a la carpeta ./figuras
"""
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

CSV = sys.argv[1] if len(sys.argv) > 1 else "resultados.csv"
OUT = Path("figuras")

# Mida de cada instància (fitxers de satellite-complex-automatic, IPC-2002)
INSTANCIAS = {
    1: {"sat": 1, "img": 3},
    8: {"sat": 4, "img": 10},
    13: {"sat": 5, "img": 24},
    17: {"sat": 12, "img": 17},
    20: {"sat": 5, "img": 40},
}
PLANIFICADORES = ["LPG-td", "COLIN", "NextFLAP"]
COLOR = {"LPG-td": "#0072B2", "COLIN": "#D55E00", "NextFLAP": "#009E73"}
MARCA = {"LPG-td": "o", "COLIN": "s", "NextFLAP": "^"}
LINEA = {"LPG-td": "-", "COLIN": "--", "NextFLAP": ":"}
TAMANO = {"LPG-td": 9, "COLIN": 6, "NextFLAP": 5}

plt.rcParams.update({"font.size": 9, "axes.grid": True, "grid.alpha": 0.3,
                     "axes.axisbelow": True})

df = pd.read_csv(CSV)

# Makespan de COLIN validat amb VAL (-t 0.001) després de separar les accions.
# Buida el diccionari ({}) per tornar als resultats originals.
CORREGIDOS = {17: 275.246, 20: 869.294}
cobertura_original = df.groupby(["planificador", "instancia"])["resuelto"].mean() * 100
for inst, valor in CORREGIDOS.items():
    filas = ((df["planificador"] == "COLIN") & (df["instancia"] == inst)
             & (df["plan_encontrado"] == 1))
    df.loc[filas, ["makespan", "resuelto"]] = [valor, 1]
# Els plans no resolts (p. ex. invàlids segons VAL) només compten per a la cobertura
resueltos = df[df["resuelto"] == 1]


def resumen(planificador, instancias, columna):
    """Mediana, mínim i màxim de les execucions resoltes (NaN si no n'hi ha cap)."""
    datos = resueltos[resueltos["planificador"] == planificador]
    g = datos.groupby("instancia")[columna].agg(["median", "min", "max"])
    return g.reindex(instancias)


def cobertura(planificador, instancias):
    datos = df[df["planificador"] == planificador]
    return (datos.groupby("instancia")["resuelto"].mean() * 100).reindex(instancias)


def motivo_sin_plan(planificador, instancia):
    """Distingue el límite de tiempo de otros motivos sin plan válido."""
    estados = df.loc[(df["planificador"] == planificador)
                     & (df["instancia"] == instancia), "estado_planificador"]
    return "tiempo agotado" if (estados == "tiempo").all() else "sin plan válido"


def barras(ax, instancias, columna, titulo, log=False):
    """Barres agrupades: mediana amb l'interval mín.-màx."""
    x = np.arange(len(instancias))
    ancho = 0.8 / len(PLANIFICADORES)
    for i, p in enumerate(PLANIFICADORES):
        r = resumen(p, instancias, columna)
        pos = x + (i - (len(PLANIFICADORES) - 1) / 2) * ancho
        error = [r["median"] - r["min"], r["max"] - r["median"]]
        ax.bar(pos, r["median"], ancho, yerr=error, capsize=3,
               color=COLOR[p], label=p)
        # Plans trobats però rebutjats per VAL: es pinten ratllats i marcats
        nv = df[(df["planificador"] == p) & (df["plan_encontrado"] == 1)
                & (df["resuelto"] == 0)]
        nv = nv.groupby("instancia")[columna].median().reindex(instancias)
        ax.bar(pos, nv, ancho, color="white", edgecolor=COLOR[p], hatch="///")
        for xi, valor in zip(pos, nv):
            if not np.isnan(valor):
                ax.annotate(f"{valor:.4g} (no válido)", (xi, valor),
                            xytext=(0, 2), textcoords="offset points",
                            ha="center", va="bottom", color=COLOR[p], fontsize=7,
                            rotation=90)
        for xi, inst, valor, maximo in zip(pos, instancias, r["median"], r["max"]):
            if np.isnan(valor) and np.isnan(nv.iloc[list(pos).index(xi)]):
                ax.text(xi, 0.03, motivo_sin_plan(p, inst), rotation=90, ha="center",
                        va="bottom", color=COLOR[p],
                        transform=ax.get_xaxis_transform())
            elif not np.isnan(valor):
                ax.annotate(f"{valor:.4g}", (xi, maximo), xytext=(0, 2),
                            textcoords="offset points", ha="center", va="bottom",
                            fontsize=7, rotation=90)
        if p == "COLIN":
            for xi, inst, maximo in zip(pos, instancias, r["max"]):
                if inst in CORREGIDOS:
                    ax.annotate("*", (xi, maximo), xytext=(0, 24),
                                textcoords="offset points", ha="center",
                                fontsize=13, color=COLOR[p])
    if log:
        ax.set_yscale("log")
    ax.margins(y=0.55)
    ax.set_xlim(-0.6, len(instancias) - 0.4)
    ax.set_xticks(x, [f"Inst. {i}\n{INSTANCIAS[i]['sat']} sat.\n"
                  f"{INSTANCIAS[i]['img']} img." for i in instancias])
    ax.set_title(titulo)
    ax.grid(axis="x", visible=False)


def guardar(fig, nombre):
    handles, labels = fig.axes[0].get_legend_handles_labels()
    nota = None
    if CORREGIDOS and nombre != "pi1_escalabilidad":
        nota = "* COLIN: plan válido tras separar las acciones (posprocesado)"
    fig.legend(handles, labels, loc="outside lower center", ncol=len(PLANIFICADORES), frameon=False,
               title=nota, title_fontsize=8)
    for ext in ("pdf", "png"):
        fig.savefig(OUT / f"{nombre}.{ext}", dpi=200)
    plt.close(fig)


def figura_pi1():
    instancias = [1, 8, 13]
    imagenes = [INSTANCIAS[i]["img"] for i in instancias]
    fig, (a, b) = plt.subplots(1, 2, figsize=(7, 3), layout="constrained")
    for p in PLANIFICADORES:
        r = resumen(p, instancias, "tiempo_s")
        a.errorbar(imagenes, r["median"],
                   yerr=[r["median"] - r["min"], r["max"] - r["median"]],
                   color=COLOR[p], marker=MARCA[p], capsize=3, label=p)
        # Estils diferents perquè es vegin les línies si coincideixen
        b.plot(imagenes, cobertura(p, instancias), color=COLOR[p],
               marker=MARCA[p], ls=LINEA[p], ms=TAMANO[p])
    a.set_yscale("log")
    a.set(title="Tiempo de cómputo", ylabel="Segundos (escala log.)")
    b.set(title="Cobertura", ylabel="% de ejecuciones resueltas", ylim=(0, 108))
    for ax in (a, b):
        ax.set_xlabel("Número de imágenes (instancia)")
        ax.set_xticks(imagenes, [f"{n}\n(inst. {i})"
                                 for n, i in zip(imagenes, instancias)])
    guardar(fig, "pi1_escalabilidad")


def figura_pi2():
    instancias = [13, 17]
    # Les instàncies no tenen el mateix nombre d'imatges: es normalitza també
    for datos in (df, resueltos):
        datos["makespan_img"] = datos["makespan"] / datos["instancia"].map(
            lambda i: INSTANCIAS[i]["img"])
    fig, ejes = plt.subplots(1, 3, figsize=(7, 3.2), layout="constrained")
    barras(ejes[0], instancias, "makespan", "Makespan")
    barras(ejes[1], instancias, "makespan_img", "Makespan por imagen")
    barras(ejes[2], instancias, "tiempo_s", "Tiempo (s, log.)", log=True)
    guardar(fig, "pi2_concurrencia")


def figura_pi3():
    fig, ejes = plt.subplots(1, 3, figsize=(7, 3.2), layout="constrained")
    for p, x in zip(PLANIFICADORES, range(len(PLANIFICADORES))):
        c = cobertura(p, [20]).iloc[0]
        ejes[0].bar(x, c, color=COLOR[p], label=p)
        texto = f"{c:.0f} %"
        if p == "COLIN" and 20 in CORREGIDOS:
            texto += f"*\n(orig. {cobertura_original[p, 20]:.0f} %)"
        ejes[0].annotate(texto, (x, c), ha="center", va="bottom")
    ejes[0].set(title="Cobertura (%)", ylim=(0, 128))
    ejes[0].set_xticks(range(len(PLANIFICADORES)), PLANIFICADORES,
                       rotation=45, ha="right")
    ejes[0].grid(axis="x", visible=False)
    barras(ejes[1], [20], "makespan", "Makespan")
    barras(ejes[2], [20], "longitud", "Longitud del plan")
    guardar(fig, "pi3_instancia20")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    resueltos = resueltos.copy()
    figura_pi1()
    figura_pi2()
    figura_pi3()

    # Taula resum per comprovar les xifres que citis al text
    tabla = df.groupby(["instancia", "planificador"]).agg(cobertura=("resuelto", "mean"))
    tabla = tabla.join(resueltos.groupby(["instancia", "planificador"])[
        ["tiempo_s", "makespan", "longitud", "memoria_mb"]].median())
    print(tabla.round(3).to_string())