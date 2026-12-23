"""Moteur OLAP Atoti : mêmes opérations que olap.py, calculées par un vrai serveur de cubes.
Installation : pip install -r requirements-atoti.txt   (Python 3.12 ou plus récent)
Si Atoti est absent, l'application utilise automatiquement le moteur pandas."""
import functools
import operator

import olap


class MoteurAtoti:
    def __init__(self, df):
        import atoti as tt
        niveaux = [n for h in olap.HIERARCHIES.values() for n in h]
        mesures = sorted({col for col, _ in olap.MESURES.values()})
        self.session = tt.Session.start()
        # 1. la table du cube, avec un film par ligne (clé = film_id)
        table = self.session.read_pandas(df[["film_id"] + niveaux + mesures], keys=["film_id"], table_name="Films")
        # 2. le cube : en mode « manual », nous définissons nous-mêmes hiérarchies et mesures
        self.cube = self.session.create_cube(table, name="CubeCinema", mode="manual")
        for nom, liste in olap.HIERARCHIES.items():
            self.cube.hierarchies[nom] = [table[n] for n in liste]
        for nom, (col, agregation) in olap.MESURES.items():
            fonction = tt.agg.sum if agregation == "sum" else tt.agg.mean
            self.cube.measures[nom] = fonction(table[col])

    @property
    def lien(self):
        return str(self.session.url)

    def _requete(self, mesure, niveaux, filtre):
        l, m = self.cube.levels, self.cube.measures
        options = {"levels": [l[n] for n in niveaux]}
        if filtre is not None:
            options["filter"] = filtre
        resultat = self.cube.query(m[mesure], **options)
        return resultat[mesure].astype(float)

    def tableau_croise(self, mesure, lignes, colonne=None, tranche=None, criteres=None):
        """tranche = (niveau, valeur) pour le SLICE ; criteres = {niveau: [valeurs]} pour le DICE."""
        l = self.cube.levels
        conditions = []
        if tranche:
            conditions.append(l[tranche[0]] == tranche[1])
        for niveau, valeurs in (criteres or {}).items():
            if valeurs:
                conditions.append(l[niveau].isin(*valeurs))
        filtre = functools.reduce(operator.and_, conditions) if conditions else None

        total_lignes = self._requete(mesure, lignes[-1:], filtre)
        total = self._requete(mesure, [], filtre).iloc[0]
        if colonne is None:
            return olap.assembler(mesure, total_lignes, total)
        # Atoti ajoute lui-même les niveaux parents ; on ne garde que la colonne demandée
        grille = self._requete(mesure, [lignes[-1], colonne], filtre)
        en_trop = [n for n in grille.index.names if n not in lignes + [colonne]]
        grille = (grille.droplevel(en_trop) if en_trop else grille).unstack(colonne)
        total_colonnes = self._requete(mesure, [colonne], filtre)
        if total_colonnes.index.nlevels > 1:
            total_colonnes = total_colonnes.droplevel([n for n in total_colonnes.index.names if n != colonne])
        return olap.assembler(mesure, total_lignes, total, grille, total_colonnes)
