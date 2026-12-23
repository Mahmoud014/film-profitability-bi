"""Démonstration des opérations OLAP avec Atoti. À lancer après l'ETL :  python demo_atoti.py"""
import db
import olap
from olap_atoti import MoteurAtoti

moteur = MoteurAtoti(olap.charger_cube(db.CONFIG_DEFAUT))
print("Interface web du cube :", moteur.lien)
M = "Recettes totales (M$)"
print("\nROLL-UP : par famille de genres\n", moteur.tableau_croise(M, ["famille"]))
print("\nDRILL-DOWN : famille puis genre\n", moteur.tableau_croise(M, ["famille", "genre"]))
print("\nTABLEAU CROISÉ : continent x public\n", moteur.tableau_croise(M, ["continent"], "public_vise"))
print("\nSLICE : décennie 2000\n", moteur.tableau_croise(M, ["famille"], tranche=("decennie", "2000")))
print("\nDICE : décennies 1990 et 2000, Europe et Asie\n",
      moteur.tableau_croise(M, ["continent"], "decennie",
                            criteres={"decennie": ["1990", "2000"], "continent": ["Europe", "Asie"]}))
input("\nAppuyez sur Entrée pour arrêter le cube.")
