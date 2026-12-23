"""Prévision d'une mesure de la table de faits à partir de ce qu'on sait AVANT la sortie du film."""
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, median_absolute_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder

NUMERIQUES = ["log_budget", "annee", "duree_min"]
CATEGORIES = ["famille", "public_vise", "continent"]
NOMS = {"log_budget": "Budget", "annee": "Année", "duree_min": "Durée", "famille": "Famille de genres",
        "public_vise": "Public visé", "continent": "Continent"}
# mesure -> (colonne, échelle logarithmique ?, unité)
CIBLES = {"Recettes (M$)": ("recettes_m", True, "M$"),
          "Nominations aux Oscars": ("nb_nominations", False, "nominations")}


def _variables(df):
    x = df[["duree_min"] + CATEGORIES].copy()
    x["annee"] = df["annee"].astype(int)
    x["log_budget"] = np.log10(df["budget_m"])
    return x[NUMERIQUES + CATEGORIES]


def _pipeline(estimateur):
    encodage = ColumnTransformer([("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORIES)],
                                 remainder="passthrough", verbose_feature_names_out=False)
    return make_pipeline(encodage, estimateur)


def entrainer(df, cible="Recettes (M$)"):
    """Compare trois modèles : 80 % des films pour apprendre, 20 % pour tester."""
    colonne, log, unite = CIBLES[cible]
    donnees = df.dropna(subset=[colonne, "budget_m"])
    donnees = donnees[donnees["budget_m"] > 0]
    if len(donnees) < 50:
        raise ValueError("Pas assez de films avec un budget connu pour entraîner un modèle.")
    x, y = _variables(donnees), donnees[colonne]
    # Les recettes vont de moins de 1 M$ à plus de 2 000 M$ : le logarithme évite
    # que quelques blockbusters écrasent tous les autres films
    aller = np.log10 if log else (lambda v: v)
    retour = (lambda v: 10 ** v) if log else (lambda v: np.clip(v, 0, None))
    x_app, x_test, y_app, y_test = train_test_split(x, y, test_size=0.2, random_state=42)

    modeles = {"Référence (valeur moyenne)": _pipeline(DummyRegressor()),
               "Régression linéaire": _pipeline(LinearRegression()),
               "Forêt aléatoire": _pipeline(RandomForestRegressor(n_estimators=300, min_samples_leaf=3,
                                                                  random_state=42))}
    scores, prevus = {}, {}
    for nom, modele in modeles.items():
        modele.fit(x_app, aller(y_app))
        brut = modele.predict(x_test)
        prevus[nom] = retour(brut)
        scores[nom] = {"R² (échelle log)" if log else "R²": r2_score(aller(y_test), brut),
                       f"Erreur absolue moyenne ({unite})": mean_absolute_error(y_test, prevus[nom]),
                       f"Erreur absolue médiane ({unite})": median_absolute_error(y_test, prevus[nom])}
    foret = modeles["Forêt aléatoire"]
    poids = pd.Series(foret[-1].feature_importances_, index=foret[0].get_feature_names_out())
    # « famille_Imaginaire », « famille_Comédie... » -> on additionne par variable d'origine
    origine = lambda n: next((NOMS[c] for c in CATEGORIES if n.startswith(c + "_")), NOMS.get(n, n))
    return {"scores": pd.DataFrame(scores).T.round(2),
            "test": pd.DataFrame({"titre": donnees.loc[y_test.index, "titre"], "reel": y_test,
                                  "prevu": prevus["Forêt aléatoire"]}),
            "importances": poids.groupby(origine).sum().sort_values(ascending=False),
            "modele": foret, "retour": retour, "log": log, "unite": unite, "cible": cible,
            "n_app": len(x_app), "n_test": len(x_test)}


def simuler(resultat, budget_m, annee, duree, famille, public, continent):
    """Prévision pour un film imaginé par le décideur."""
    film = pd.DataFrame([{"budget_m": budget_m, "annee": annee, "duree_min": duree, "famille": famille,
                          "public_vise": public, "continent": continent}])
    return float(resultat["retour"](resultat["modele"].predict(_variables(film)))[0])
