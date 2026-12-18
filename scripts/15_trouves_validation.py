"""Étape 15 : décrochages trouvés en validation par les 14 candidats et les références (pour information).

Lancement, depuis la racine du dépôt :
    python scripts/15_trouves_validation.py
Durée : une vingtaine de minutes (recherches de réglages des modèles de niveau 2).

  - même mesure qu'au test (scripts/13_apres_test.py) : parmi les 10 % les plus à risque de chaque année
    validée (src.test_final.dans_les_plus_a_risque), combien de décrochages (y = 1) sont trouvés ;
  - refait, pour chaque candidat, les prédictions des 5 plis de validation (au moins 3 années
    d'entraînement) avec la procédure de scripts/10_modeles.py (src.modeles.fabrique_predire, mêmes
    réglages, même graine) ; la règle naïve avec scripts/08_references.py ;
  - contrôle : la PR-AUC de chaque pli refait doit redonner celle du journal (scores_par_pli.csv, à 1e-4
    près), sinon le script s'arrête ;
  - le hasard donne la même probabilité à tous : son nombre attendu de trouvés est donné ;
  - n'utilise que l'entraînement ; ne charge aucun modèle enregistré, ne touche pas au test ; ne change
    ni le journal ni le choix du modèle.
Produit (agrégés, aucun FINESS) : resultats/09_apres_test/tableaux/trouves_en_validation.csv (par pli) et
trouves_en_validation_total.csv (5 plis ensemble).
"""

import importlib.util
import json
import sys
import time
import warnings
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402
from sklearn.metrics import average_precision_score  # noqa: E402

from src.config import charger_config, chemin_donnees, racine_projet  # noqa: E402
from src.decoupage import plis_par_annee  # noqa: E402
from src.modeles import ajouter_annee_avant, fabrique_predire  # noqa: E402
from src.test_final import dans_les_plus_a_risque  # noqa: E402
from src.variables import VARIABLES_DU_PASSE  # noqa: E402

PART_LISTE = 0.1
TOLERANCE = 1e-4


def references(racine):
    """predire_hasard et predire_regle_naive de scripts/08_references.py."""
    spec = importlib.util.spec_from_file_location("references", racine / "scripts/08_references.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return {"E001": module.predire_hasard, "E002": module.predire_regle_naive}


def main():
    config, racine = charger_config(), racine_projet()
    graine, d = config["projet"]["graine"], config["decoupage"]
    modeles = racine / "resultats/06_modeles"
    journal = pd.read_csv(modeles / "journal_experiences.csv").set_index("id")
    scores_pli = pd.read_csv(modeles / "scores_par_pli.csv")
    scores_pli = scores_pli[scores_pli["population"] == "toutes"].set_index(["id", "pli"])["pr_auc"]
    candidats = pd.read_csv(racine / "resultats/06_test/tableaux/candidats_pour_information.csv")["id"].tolist()

    dossier = chemin_donnees(config, "dossier_preparees")
    table = pd.read_parquet(dossier / "modelisation_mco.parquet")
    panel = pd.read_parquet(dossier / "panel_mco.parquet")
    base = table[table["partie"] == "entrainement"].sort_values(["t", "fi"]).reset_index(drop=True)
    sans_passe = base.drop(columns=[c for c in VARIABLES_DU_PASSE if c in base])
    refs = references(racine)

    lignes = []
    for id_ in ["E001", "E002", *candidats]:
        debut = time.time()
        if id_ in refs:
            donnees, predire = sans_passe, refs[id_]
        else:
            r = json.loads(journal.loc[id_, "reglages"])
            donnees = ajouter_annee_avant(base if r.get("passe") else sans_passe, panel)
            predire = fabrique_predire(journal.loc[id_, "modele"], r["niveau"], graine, d["annees_min_choix_modele"],
                                       platt=bool(r.get("platt", False)))
        plis = plis_par_annee(donnees["t"].to_numpy(), d["annees_min_entrainement"])
        for numero, (i_entr, i_val) in enumerate(plis, 1):
            entr, val = donnees.iloc[i_entr], donnees.iloc[i_val]
            if entr["t"].nunique() < d["annees_min_choix_modele"]:
                continue
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                p, _ = predire(entr, val)
            val = val.assign(p=pd.Series(p, index=val.index, dtype=float))
            pr_auc, attendu = average_precision_score(val["y"], val["p"]), scores_pli.loc[(id_, numero)]
            if abs(pr_auc - attendu) > TOLERANCE:
                sys.exit(f"{id_}, pli {numero} : PR-AUC refaite {pr_auc:.4f}, journal {attendu:.4f} : arrêt.")
            signale = dans_les_plus_a_risque(val, "p", PART_LISTE)
            k, y1 = int(signale.sum()), int(val["y"].sum())
            trouves = k * y1 / len(val) if id_ == "E001" else int((signale & (val["y"] == 1)).sum())
            lignes.append({"id": id_, "modele": journal.loc[id_, "modele"], "pli": numero,
                           "annee_validee": int(val["t"].iloc[0]), "lignes": len(val), "y1": y1, "signales": k,
                           "trouves": trouves, "pr_auc": pr_auc, "pr_auc_journal": attendu})
        print(f"{id_} {journal.loc[id_, 'modele']} : {time.time() - debut:.0f} s, PR-AUC des plis conforme au journal")

    par_pli = pd.DataFrame(lignes)
    total = (par_pli.groupby(["id", "modele"], sort=False)
             .agg(plis=("pli", "size"), lignes=("lignes", "sum"), y1=("y1", "sum"), signales=("signales", "sum"),
                  trouves=("trouves", "sum"), pr_auc_moyenne=("pr_auc", "mean")).reset_index())
    total["part_trouvee"] = total["trouves"] / total["y1"]
    sortie = racine / "resultats/09_apres_test/tableaux"
    sortie.mkdir(parents=True, exist_ok=True)
    par_pli.to_csv(sortie / "trouves_en_validation.csv", index=False)
    total.to_csv(sortie / "trouves_en_validation_total.csv", index=False)
    print(total.round(4).to_string(index=False))
    print(f"Tableaux : {sortie}")


if __name__ == "__main__":
    main()
