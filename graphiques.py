"""Graphiques du tableau de bord (matplotlib). Chaque fonction reçoit les données filtrées et rend une figure."""
import numpy as np
from matplotlib.figure import Figure
from matplotlib.ticker import FuncFormatter

BLEU, ORANGE, ENCRE, GRIS, GRILLE = "#2a78d6", "#eb6834", "#1f1f1e", "#5f5e5a", "#e4e3df"


def _figure(titre, sous_titre="", taille=(7, 4)):
    fig = Figure(figsize=taille, layout="constrained")
    ax = fig.subplots()
    ax.set_title(titre + (f"\n{sous_titre}" if sous_titre else ""), loc="left", fontsize=11, color=ENCRE)
    for cote in ("top", "right", "left"):
        ax.spines[cote].set_visible(False)
    ax.spines["bottom"].set_color(GRILLE)
    ax.tick_params(colors=GRIS, labelsize=9, length=0)
    ax.set_axisbelow(True)
    return fig, ax


def _nombre(v, decimales=0):
    return f"{v:,.{decimales}f}".replace(",", " ").replace(".", ",")


def _barres(serie, titre, sous_titre, decimales=0, unite=""):
    fig, ax = _figure(titre, sous_titre, (7, max(2.6, 0.34 * len(serie) + 1.1)))
    barres = ax.barh(serie.index.astype(str), serie.values, color=BLEU, height=0.68)
    ax.bar_label(barres, [_nombre(v, decimales) + unite for v in serie.values], padding=4, fontsize=8.5, color=ENCRE)
    ax.invert_yaxis()
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.margins(x=0.14)
    return fig


def courbe_annees(df):
    """COURBE : recettes cumulées des films par année de sortie."""
    s = df.groupby(df["annee"].astype(int))["recettes_m"].sum() / 1000
    s = s.reindex(range(int(s.index.min()), int(s.index.max()) + 1), fill_value=0)
    fig, ax = _figure("Recettes par année de sortie", "Milliards de dollars courants")
    ax.plot(s.index, s.values, color=BLEU, linewidth=2, marker="o" if len(s) < 15 else None)
    ax.grid(axis="y", color=GRILLE)
    ax.set_ylim(bottom=0)
    ax.xaxis.get_major_locator().set_params(integer=True)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}".replace(".", ",")))
    return fig


def histogramme_durees(df):
    """HISTOGRAMME : répartition des films selon leur durée."""
    fig, ax = _figure("Répartition des durées", "Nombre de films par tranche de 10 minutes")
    d = df["duree_min"].dropna()
    ax.hist(d, bins=np.arange(d.min() // 10 * 10, d.max() + 20, 10), color=BLEU, edgecolor="white", linewidth=1.5)
    ax.axvline(d.mean(), color=ORANGE, linewidth=2)
    ax.annotate(f"moyenne : {d.mean():.0f} min", (d.mean(), 1), xycoords=("data", "axes fraction"),
                xytext=(6, -10), textcoords="offset points", fontsize=9, color=ENCRE)
    ax.grid(axis="y", color=GRILLE)
    ax.yaxis.get_major_locator().set_params(integer=True)
    ax.set_xlabel("Durée (minutes)", fontsize=9, color=GRIS)
    return fig


def barres_genres(df):
    """BARRES : les 12 genres qui rapportent le plus."""
    s = df.groupby("genre")["recettes_m"].sum().nlargest(12) / 1000
    return _barres(s, "Recettes par genre", "Milliards de dollars, 12 premiers genres", 1)


def barres_rentabilite(df):
    """BARRES : dollars de recettes pour 1 dollar de budget, par tranche de budget."""
    connus = df.dropna(subset=["benefice_m"])
    g = connus.groupby("tranche_budget")[["recettes_m", "budget_m"]].sum()
    s = g["recettes_m"] / g["budget_m"]
    s.index = [i.split(". ", 1)[-1] for i in s.index]
    return _barres(s, "Rentabilité selon le budget", "Dollars de recettes pour 1 dollar de budget", 1, " $")


def barres_mois(df):
    """BARRES : recettes moyennes par film selon le mois de sortie."""
    s = df.groupby("mois_sortie")["recettes_m"].mean().dropna()
    s.index = [i.split(" ", 1)[1] for i in s.index]
    return _barres(s, "Recettes moyennes selon le mois de sortie", "Millions de dollars par film")


def top_films(df, n=10):
    """BARRES : les films aux plus grosses recettes."""
    t = df.dropna(subset=["recettes_m"]).nlargest(n, "recettes_m")
    s = t.set_index(t["titre"].str.slice(0, 38) + " (" + t["annee"] + ")")["recettes_m"]
    return _barres(s, f"Top {len(s)} des films", "Recettes en millions de dollars")


def reel_prevu(resultat):
    """NUAGE : valeurs réelles / valeurs prévues sur les films de test."""
    r = resultat["test"]
    fig, ax = _figure("Valeurs réelles et valeurs prévues", f"{len(r)} films de test, jamais vus par le modèle", (6.5, 4.8))
    bornes = [min(r["reel"].min(), r["prevu"].min()), max(r["reel"].max(), r["prevu"].max())]
    ax.plot(bornes, bornes, color=ORANGE, linewidth=2, label="prévision parfaite")
    ax.scatter(r["reel"], r["prevu"], s=34, color=BLEU, alpha=0.65, edgecolor="white", linewidth=0.8, label="un film")
    if resultat["log"]:
        ax.set_xscale("log")
        ax.set_yscale("log")
        for axe in (ax.xaxis, ax.yaxis):
            axe.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}".replace(".", ",")))
    ax.set_xlabel(f"Réel ({resultat['unite']})", fontsize=9, color=GRIS)
    ax.set_ylabel(f"Prévu ({resultat['unite']})", fontsize=9, color=GRIS)
    ax.grid(color=GRILLE)
    ax.legend(frameon=False, fontsize=9, loc="upper left")
    return fig


def importances(resultat):
    """BARRES : poids de chaque variable dans la prévision."""
    return _barres(resultat["importances"] * 100, "Ce qui compte dans la prévision",
                   "Importance de chaque variable (forêt aléatoire)", 0, " %")
