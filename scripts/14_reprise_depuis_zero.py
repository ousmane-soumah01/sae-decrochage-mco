"""Étape 14 : la reprise depuis zéro, comparée au projet (validation seulement, pour information).

Question : les règles de choix complétées pendant le projet (chaîne complète pour chaque modèle, Platt au
bout de chaque chaîne, conditions de candidature) auraient-elles désigné le même modèle final si elles
avaient été appliquées à tous les modèles dès le début ?

La reprise (faite le 10/12/2026, dans un dossier à part, sans lien avec le dépôt distant) :
  1. code du dépôt au commit 7928355 (git archive : src, scripts, tests, config.yaml, requirements.txt…),
     avec choix_modele.remplacees vidé (aucune expérience refaite) ;
  2. données refaites depuis les archives : scripts 00, 01, 02, 03, 05, puis 08 (références) ;
  3. toutes les étapes de tous les modèles, d'un coup :
         python scripts/10_modeles.py --modele tous --niveau 1
         python scripts/10_modeles.py --modele tous --niveau 1 --passe
         python scripts/10_modeles.py --modele <m> --niveau 2           (16 modèles qui ont une grille)
         python scripts/10_modeles.py --modele <m> --niveau 2 --passe   (les mêmes 16)
  4. python scripts/10_modeles.py --tableau, puis Platt sur chaque bout de chaîne signalé « étape manquante »
     (--platt, à son niveau et avec ou sans le passé), puis de nouveau --tableau.
Ni réapprentissage (11), ni test (12).

Lancement, depuis la racine du dépôt :
    python scripts/14_reprise_depuis_zero.py --reprise <dossier de la reprise>
Lit, dans la reprise : resultats/06_modeles/journal_experiences.csv et tableaux/diagnostic_modeles.csv ;
dans le dépôt : les mêmes fichiers et choix_modele.remplacees.
Produit (resultats/10_reprise_depuis_zero/tableaux/) : le journal et la table des chaînes de la reprise,
la comparaison étape par étape, les candidats et le modèle final des deux côtés, un résumé.
"""

import argparse
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd  # noqa: E402

from src.apres_test import CLE_ETAPE, comparer_journaux, etapes_du_journal  # noqa: E402
from src.config import charger_config, racine_projet  # noqa: E402

COLONNES_CHAINES = [*CLE_ETAPE, "id", "pr_auc_validation", "roc_auc_validation", "brier_validation",
                    "plis_gagnes_contre_regle_naive", "bout_de_chaine", "candidat", "tres_proche_du_meilleur", "final"]


def lire(dossier):
    modeles = Path(dossier) / "resultats/06_modeles"
    return (pd.read_csv(modeles / "journal_experiences.csv"),
            pd.read_csv(modeles / "tableaux/diagnostic_modeles.csv"))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reprise", required=True, help="dossier racine de la reprise depuis zéro")
    args = parser.parse_args()
    config, racine = charger_config(), racine_projet()
    reprise = Path(args.reprise).resolve()
    if reprise == racine:
        sys.exit("--reprise doit désigner le dossier de la reprise, pas ce dépôt.")
    journal_p, chaines_p = lire(racine)
    journal_r, chaines_r = lire(reprise)
    remplacees = config["choix_modele"]["remplacees"] or {}

    comparaison = comparer_journaux(etapes_du_journal(journal_p, remplacees), etapes_du_journal(journal_r))
    cles = [c for c in COLONNES_CHAINES if c in chaines_r.columns]
    choix = pd.concat([t.loc[t["candidat"] == True, cles].assign(cote=cote)  # noqa: E712
                       for cote, t in (("projet", chaines_p), ("reprise", chaines_r))])
    finals = {cote: t.loc[t["final"] == True, CLE_ETAPE + ["id"]]  # noqa: E712
              for cote, t in (("projet", chaines_p), ("reprise", chaines_r))}
    meme_final = (len(finals["projet"]) == len(finals["reprise"]) == 1 and
                  finals["projet"][CLE_ETAPE].values.tolist() == finals["reprise"][CLE_ETAPE].values.tolist())
    statuts = comparaison["statut"].value_counts()
    resume = pd.Series({
        "experiences_projet_hors_references": int((~journal_p["modele"].isin(["hasard", "regle_naive"])).sum()),
        "experiences_remplacees_projet": len(remplacees),
        "experiences_reprise_hors_references": int((~journal_r["modele"].isin(["hasard", "regle_naive"])).sum()),
        **{f"etapes_{s.replace(' ', '_')}": int(statuts.get(s, 0))
           for s in ("identique", "différente", "nouvelle", "absente de la reprise")},
        "candidats_projet": int((chaines_p["candidat"] == True).sum()),  # noqa: E712
        "candidats_reprise": int((chaines_r["candidat"] == True).sum()),  # noqa: E712
        "final_projet": finals["projet"]["id"].str.cat(sep=" "),
        "final_reprise": finals["reprise"]["id"].str.cat(sep=" "),
        "meme_modele_final": meme_final}, name="valeur")

    sortie = racine / "resultats/10_reprise_depuis_zero/tableaux"
    sortie.mkdir(parents=True, exist_ok=True)
    journal_r.to_csv(sortie / "journal_reprise.csv", index=False)
    chaines_r[cles].to_csv(sortie / "chaines_reprise.csv", index=False)
    comparaison.to_csv(sortie / "comparaison_par_etape.csv", index=False)
    choix.to_csv(sortie / "candidats_projet_et_reprise.csv", index=False)
    resume.to_frame().to_csv(sortie / "resume.csv")

    for cle, valeur in resume.items():
        print(f"{cle} : {valeur}")
    print(f"Tableaux : {sortie}")


if __name__ == "__main__":
    main()
