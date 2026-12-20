"""Étape 11 (C5) : réapprentissage final des candidats sur tout l'entraînement.

Lancement, depuis la racine du dépôt (après scripts/10_modeles.py, code commité) :
    python scripts/11_reapprendre.py                 (les 14 bouts de chaîne candidats)
    python scripts/11_reapprendre.py --ids E069      (seulement certains, pour un essai)
Règle : docs/decisions.md, bloc « Réapprentissage final des candidats (C5) ».

  - candidats : bout de chaîne et candidat dans resultats/06_modeles/tableaux/diagnostic_modeles.csv ;
    modèle, niveau, passé, Platt et graine relus dans le journal ; une expérience faite avec une version
    antérieure de la table (E011, avant l'ajout des 4 variables du passé, les 58 autres colonnes
    identiques) est signalée, et c'est le contrôle du pli 7 qui dit si elle est reproduite ;
  - données : tout l'entraînement (partie == "entrainement", 2013-2018, 2021, 2022) ; arrêt si une
    année du test ou de la période covid s'y trouve ; rien n'est prédit sur le test ;
  - contrôle de reproduction, pour tous les modèles avant tout enregistrement : le pli 7 (appris
    jusqu'en 2021, validé sur 2022) est refait avec reapprendre et comparé au journal : PR-AUC et Brier
    (le journal les garde à 4 décimales : écart toléré 0,00005), réglages choisis (identiques),
    a et b de Platt et ordonnée (écart toléré 1e-6), coefficients et importances (gardés à 5 décimales :
    écart toléré 0,00001). Un écart arrête le script sans rien enregistrer ;
  - puis chaque modèle est réappris sur tout l'entraînement (src.modeles.reapprendre), enregistré
    dans modeles/<id>.joblib, relu, et ses probabilités sur l'entraînement comparées à celles du
    modèle en mémoire (identiques).
Produit : modeles/<id>.joblib ; resultats/07_reapprentissage/modeles_reappris.csv (une ligne par
modèle) et controle_pli_7.csv (chaque valeur comparée).
"""

import argparse
import ast
import datetime
import hashlib
import json
import platform
import sys
import time
import warnings
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import sklearn  # noqa: E402

from src.config import charger_config, chemin_donnees, racine_projet  # noqa: E402
from src.decoupage import plis_par_annee  # noqa: E402
from src.evaluation import FICHIER_JOURNAL, FICHIER_SCORES, empreinte, scores, version_du_code  # noqa: E402
from src.modeles import ajouter_annee_avant, predire_probabilites, reapprendre  # noqa: E402
from src.variables import VARIABLES_DU_PASSE  # noqa: E402

TOLERANCE_SCORES = 5e-5        # journal à 4 décimales
TOLERANCE_PARAMETRES = 1e-6    # a, b de Platt et ordonnée, gardés en entier
TOLERANCE_ARRONDIS = 1e-5      # coefficients et importances, gardés à 5 décimales


def lire_parametre(valeur):
    """Les paramètres du journal sont gardés en texte (repr Python) : on les relit."""
    if isinstance(valeur, str):
        try:
            return ast.literal_eval(valeur)
        except (ValueError, SyntaxError):
            return valeur
    return valeur


def comparer(id_, nom, attendu, obtenu, tolerance):
    ecart = abs(float(obtenu) - float(attendu))
    return {"id": id_, "valeur": nom, "journal": float(attendu), "refait": float(obtenu), "ecart": ecart,
            "tolerance": tolerance, "ok": bool(ecart <= tolerance + 1e-12)}


def controle_pli_7(id_, x, donnees, plis, graine, annees_min, interdites, scores_journal, parametres_journal):
    """Refait le dernier pli avec reapprendre ; renvoie la liste des comparaisons au journal."""
    i_e, i_v = plis[-1]
    entr, val = donnees.iloc[i_e], donnees.iloc[i_v]
    m = reapprendre(x["modele"], x["niveau"], graine, entr, x["platt"], annees_min, interdites)
    p = predire_probabilites(m, val)
    s = scores(val["y"], p, entr["y"].mean())
    j = scores_journal[(scores_journal["id"] == id_) & (scores_journal["pli"] == len(plis))
                       & (scores_journal["population"] == "toutes")].iloc[0]
    lignes = [comparer(id_, "pr_auc", j["pr_auc"], s["pr_auc"], TOLERANCE_SCORES),
              comparer(id_, "brier", j["brier"], s["brier"], TOLERANCE_SCORES)]
    appris = {k: lire_parametre(v) for k, v in parametres_journal[len(plis) - 1].items()}
    if x["niveau"] == 2:
        attendu = appris.get("reglages_choisis")
        lignes.append({"id": id_, "valeur": "reglages_choisis", "journal": str(attendu), "refait": str(m["reglages"]),
                       "ecart": np.nan, "tolerance": 0, "ok": attendu == m["reglages"]})
    if x["platt"]:
        pj = appris["platt"]
        lignes += [comparer(id_, "platt_a", pj["a"], m["calibration"].a_, TOLERANCE_PARAMETRES),
                   comparer(id_, "platt_b", pj["b"], m["calibration"].b_, TOLERANCE_PARAMETRES),
                   comparer(id_, "lignes_hors_echantillon", pj["lignes_hors_echantillon"],
                            m["lignes_hors_echantillon"], 0)]
    if "ordonnee" in appris:
        lignes.append(comparer(id_, "ordonnee", appris["ordonnee"], m["parametres"]["ordonnee"], TOLERANCE_PARAMETRES))
    for cle in ("coefficients", "importances"):
        if cle in appris:
            refait = m["parametres"].get(cle, {})
            manque = set(appris[cle]) ^ set(refait)
            ecart = max((abs(appris[cle][v] - refait[v]) for v in appris[cle] if v in refait), default=0.0)
            lignes.append({"id": id_, "valeur": f"{cle} (plus grand écart, {len(appris[cle])} variables)",
                           "journal": np.nan, "refait": np.nan, "ecart": ecart, "tolerance": TOLERANCE_ARRONDIS,
                           "ok": not manque and ecart <= TOLERANCE_ARRONDIS + 1e-12})
    return lignes


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--ids", nargs="+", help="seulement ces candidats (par défaut : tous)")
    args = parser.parse_args()

    config = charger_config()
    racine, graine, d = racine_projet(), config["projet"]["graine"], config["decoupage"]
    commit, modifie = version_du_code(racine)
    if modifie:
        sys.exit("Code modifié non commité (src/, scripts/, config.yaml) : commiter avant le réapprentissage final.")
    interdites = list(d["annees_test"]) + list(d["passages_exclus"])

    resultats = racine / "resultats" / "06_modeles"
    tableau = pd.read_csv(resultats / "tableaux" / "diagnostic_modeles.csv", dtype={"id": str})
    candidats = tableau[tableau["candidat"] & tableau["bout_de_chaine"]]
    final = tableau.loc[tableau["final"], "id"].tolist()
    if args.ids:
        inconnus = set(args.ids) - set(candidats["id"])
        if inconnus:
            sys.exit(f"Pas des bouts de chaîne candidats : {sorted(inconnus)}")
        candidats = candidats[candidats["id"].isin(args.ids)]
    journal = pd.read_csv(resultats / FICHIER_JOURNAL, dtype={"id": str}).set_index("id")
    scores_journal = pd.read_csv(resultats / FICHIER_SCORES, dtype={"id": str})

    chemin_table = chemin_donnees(config, "dossier_preparees") / "modelisation_mco.parquet"
    signature = empreinte(chemin_table)
    table = pd.read_parquet(chemin_table)
    panel = pd.read_parquet(chemin_donnees(config, "dossier_preparees") / "panel_mco.parquet")
    entrainement = table[table["partie"] == "entrainement"].sort_values(["t", "fi"]).reset_index(drop=True)
    if set(entrainement["t"]) & set(interdites):
        sys.exit(f"Années interdites dans l'entraînement : {sorted(set(entrainement['t']) & set(interdites))}")
    entrainement = ajouter_annee_avant(entrainement, panel)
    print(f"Entraînement : {len(entrainement)} lignes, années {sorted(entrainement['t'].unique().tolist())} ;"
          f" {len(candidats)} candidats ; modèle final {final} ; code {commit}")

    experiences = []
    for id_ in candidats["id"]:
        j = journal.loc[id_]
        r = json.loads(j["reglages"])
        x = {"modele": j["modele"], "niveau": int(r["niveau"]), "passe": bool(r.get("passe", False)),
             "platt": bool(r.get("platt", False))}
        if int(j["graine"]) != graine:
            sys.exit(f"{id_} : graine différente de celle de l'expérience ; rien n'est enregistré.")
        x["meme_table"] = j["empreinte_table"] == signature
        if not x["meme_table"]:
            print(f"{id_} : expérience faite avec une version antérieure de la table (avant l'ajout des variables"
                  f" du passé) ; le contrôle du pli 7 dira si le modèle est reproduit")
        experiences.append((id_, x))

    def donnees_de(x):
        return entrainement if x["passe"] else entrainement.drop(columns=VARIABLES_DU_PASSE)

    # 1. Contrôle de reproduction (pli 7), pour tous, avant tout enregistrement
    controles = []
    for id_, x in experiences:
        donnees = donnees_de(x)
        plis = plis_par_annee(donnees["t"].to_numpy(), d["annees_min_entrainement"])
        parametres = json.loads((resultats / "parametres" / f"{id_}.json").read_text(encoding="utf-8"))
        debut = time.time()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            lignes = controle_pli_7(id_, x, donnees, plis, graine, d["annees_min_choix_modele"], interdites,
                                    scores_journal, parametres)
        controles += lignes
        ok = all(c["ok"] for c in lignes)
        print(f"Contrôle pli 7, {id_} {x['modele']} : {'identique' if ok else 'ÉCART'}"
              f" ({len(lignes)} valeurs, {time.time() - debut:.0f} s)")
    sortie = racine / "resultats" / "07_reapprentissage"
    sortie.mkdir(parents=True, exist_ok=True)
    controles = pd.DataFrame(controles)
    if not controles["ok"].all():
        print(controles[~controles["ok"]].to_string(index=False))
        sys.exit("Contrôle de reproduction échoué : rien n'est enregistré.")
    controles.to_csv(sortie / "controle_pli_7.csv", index=False)

    # 2. Réapprentissage sur tout l'entraînement, enregistrement, relecture
    dossier_modeles = racine / "modeles"
    dossier_modeles.mkdir(exist_ok=True)
    versions = {"python": platform.python_version(), "scikit-learn": sklearn.__version__,
                "numpy": np.__version__, "pandas": pd.__version__, "joblib": joblib.__version__}
    lignes = []
    for id_, x in experiences:
        donnees = donnees_de(x)
        debut = time.time()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            m = reapprendre(x["modele"], x["niveau"], graine, donnees, x["platt"], d["annees_min_choix_modele"],
                            interdites)
        duree = time.time() - debut
        m.update({"id": id_, **{k: v for k, v in x.items() if k != "meme_table"}, "graine": graine, "final": id_ in final, "commit": commit,
                  "empreinte_table": signature, "date": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                  "versions": versions})
        fichier = dossier_modeles / f"{id_}.joblib"
        joblib.dump(m, fichier)
        relu = joblib.load(fichier)
        if not np.array_equal(predire_probabilites(relu, donnees), predire_probabilites(m, donnees)):
            sys.exit(f"{id_} : le modèle relu ne donne pas les mêmes probabilités.")
        c = m["calibration"]
        lignes.append({"id": id_, "modele": x["modele"], "niveau": x["niveau"], "passe": x["passe"],
                       "platt": x["platt"], "final": id_ in final, "lignes_apprises": m["lignes"],
                       "annees_apprises": " ".join(map(str, m["annees"])),
                       "reglages": json.dumps(m["reglages"], default=str) if m["reglages"] else "niveau 1",
                       "platt_a": c.a_ if c is not None else np.nan, "platt_b": c.b_ if c is not None else np.nan,
                       "lignes_hors_echantillon": m["lignes_hors_echantillon"],
                       "controle_pli_7": "identique", "duree_s": round(duree, 1), "fichier": f"modeles/{id_}.joblib",
                       "md5": hashlib.md5(fichier.read_bytes()).hexdigest(), "commit": commit,
                       "empreinte_table": signature, "meme_table_que_l_experience": x["meme_table"]})
        print(f"{id_} {x['modele']} réappris ({m['lignes']} lignes, {duree:.0f} s) : réglages "
              f"{lignes[-1]['reglages']}" + (f" ; Platt a = {c.a_:.4f}, b = {c.b_:.4f}, "
                                             f"{m['lignes_hors_echantillon']} lignes" if c is not None else ""))
    fichier_csv = sortie / "modeles_reappris.csv"
    nouveau = pd.DataFrame(lignes)
    if args.ids and fichier_csv.exists():
        ancien = pd.read_csv(fichier_csv, dtype={"id": str})
        nouveau = pd.concat([ancien[~ancien["id"].isin(nouveau["id"])], nouveau]).sort_values("id")
    nouveau.to_csv(fichier_csv, index=False)
    print(f"Modèles : {dossier_modeles} ; tableau : {fichier_csv}")


if __name__ == "__main__":
    main()
