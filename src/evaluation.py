"""Évaluation des modèles : scores pli par pli contre le hasard, et journal des expériences.

Règles (docs/decisions.md, « Découpage et évaluation » et « Journal des expériences ») :
  - un modèle est évalué en validation croisée par année, sur l'entraînement seulement ;
    le test n'entre jamais dans le journal (evaluer_par_pli refuse une autre partie) ;
  - trois populations : toutes les lignes, les décrochages contre les stables, les sorties
    contre les stables ; le Brier n'a de sens que pour « toutes » (le modèle prédit un y = 1
    quelconque, pas un décrochage ou une sortie en particulier) ;
  - chaque score est comparé à son niveau du hasard sur le même pli : PR-AUC = part de y = 1
    de l'année validée, ROC-AUC = 0,5, Brier d'une prédiction constante égale à la part de
    y = 1 de l'entraînement du pli ;
  - le journal ne fait qu'ajouter : un identifiant déjà pris est refusé, rien n'est effacé ;
  - sur-apprentissage : avec entrainement_aussi, le modèle de chaque pli est aussi évalué sur son
    propre entraînement (population « toutes_entrainement ») ; un grand écart entre entraînement
    et validation signale un modèle qui apprend par cœur ;
  - un score hors de [0 ; 1] (régression linéaire sur y) est gardé tel quel pour PR-AUC et
    ROC-AUC, qui ne lisent que l'ordre, et ramené dans [0 ; 1] pour le Brier.
"""

import hashlib
import json
import subprocess

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score

# Classes gardées dans chaque population (colonne « classe » de la table de modélisation).
POPULATIONS = {
    "toutes": ("stable", "decrochage", "sortie"),
    "decrochages": ("stable", "decrochage"),
    "sorties": ("stable", "sortie"),
}
METRIQUES = ["pr_auc", "roc_auc", "brier"]
FICHIER_JOURNAL = "journal_experiences.csv"
FICHIER_SCORES = "scores_par_pli.csv"
DOSSIER_PARAMETRES = "parametres"


def scores(y, p, p_hasard):
    """PR-AUC, ROC-AUC et Brier des probabilités p, et leurs niveaux du hasard.

    p_hasard : la probabilité constante du hasard (part de y = 1 de l'entraînement du pli).
    Le Brier lit p ramené dans [0 ; 1] ; PR-AUC et ROC-AUC lisent p tel quel (l'ordre seulement).
    """
    y, p = np.asarray(y), np.asarray(p, dtype=float)
    return {"pr_auc": average_precision_score(y, p), "roc_auc": roc_auc_score(y, p),
            "brier": brier_score_loss(y, np.clip(p, 0, 1)),
            "pr_auc_hasard": float(y.mean()), "roc_auc_hasard": 0.5,
            "brier_hasard": brier_score_loss(y, np.full(len(y), p_hasard))}


def evaluer_par_pli(table, plis, predire, entrainement_aussi=False):
    """Entraîne et évalue un modèle sur chaque pli, pour les trois populations.

    table : lignes d'entraînement (colonnes t, y, classe, partie et variables), dans l'ordre des plis.
    plis : liste de (indices d'entraînement, indices de validation) (src.decoupage.plis_par_annee).
    predire(entrainement, validation) -> (probabilités pour la validation, paramètres appris : dict).
    entrainement_aussi : le même modèle prédit aussi les lignes de son entraînement (un seul
    apprentissage : predire reçoit la validation suivie de l'entraînement) ; scores ajoutés sous la
    population « toutes_entrainement ». Pour les k plus proches voisins, une ligne d'entraînement
    est sa propre voisine : son score d'entraînement est optimiste par construction.
    Renvoie (scores : une ligne par pli et par population, paramètres : une entrée par pli).
    """
    if "partie" in table and set(table["partie"]) != {"entrainement"}:
        raise ValueError("evaluer_par_pli n'utilise que l'entraînement : le test n'entre jamais dans le journal.")
    lignes, parametres = [], []
    for numero, (i_entr, i_val) in enumerate(plis, 1):
        entr, val = table.iloc[i_entr], table.iloc[i_val]
        if entrainement_aussi:
            p, appris = predire(entr, pd.concat([val, entr]))
            p = np.asarray(p, dtype=float)
            p, p_entr = p[:len(val)], p[len(val):]
        else:
            p, appris = predire(entr, val)
        val = val.assign(p=np.asarray(p, dtype=float))
        parametres.append({"pli": numero, "annee_validee": int(val["t"].iloc[0]), **appris})
        for population, classes in POPULATIONS.items():
            v = val[val["classe"].isin(classes)]
            s = scores(v["y"], v["p"], entr["y"].mean())
            if population != "toutes":
                s["brier"] = s["brier_hasard"] = np.nan
            lignes.append({"pli": numero, "annee_validee": int(val["t"].iloc[0]),
                           "annees_entrainement": int(entr["t"].nunique()), "population": population,
                           "lignes": len(v), "y1": int(v["y"].sum()), **s})
        if entrainement_aussi:
            s = scores(entr["y"], p_entr, entr["y"].mean())
            lignes.append({"pli": numero, "annee_validee": int(val["t"].iloc[0]),
                           "annees_entrainement": int(entr["t"].nunique()), "population": "toutes_entrainement",
                           "lignes": len(entr), "y1": int(entr["y"].sum()), **s})
    return pd.DataFrame(lignes), parametres


def resumer(scores_par_pli, annees_min=3):
    """Moyennes des scores de la population « toutes » sur tous les plis, et sur les plis qui ont
    au moins annees_min années d'entraînement (decoupage.annees_min_choix_modele : le modèle est
    choisi sur ces plis ; tous les plis donnent la courbe d'apprentissage)."""
    toutes = scores_par_pli[scores_par_pli["population"] == "toutes"]
    assez = toutes[toutes["annees_entrainement"] >= annees_min]
    resume = {}
    for m in METRIQUES:
        resume[f"{m}_{len(toutes)}_plis"] = toutes[m].mean()
        resume[f"{m}_{len(assez)}_plis"] = assez[m].mean()
    return resume


def bat_la_regle_naive(scores_modele, scores_regle, annees_min, plis_gagnes_min, metrique="pr_auc"):
    """Le modèle peut-il être retenu ? Population « toutes », pli par pli (decoupage dans config.yaml).

    Retenu s'il bat la règle naïve sur la moyenne de tous les plis ET sur au moins plis_gagnes_min
    des plis qui ont au moins annees_min années d'entraînement (un pli seul est trop bruité pour
    exiger de gagner partout). scores_* : sorties de evaluer_par_pli sur les mêmes plis.
    Renvoie un dict : ecart_moyen_tous_plis, plis_gagnes, plis_comptes, retenu.
    """
    def toutes(s):
        return s[s["population"] == "toutes"].set_index("pli")
    m, r = toutes(scores_modele), toutes(scores_regle)
    if list(m.index) != list(r.index):
        raise ValueError("Le modèle et la règle naïve ne sont pas évalués sur les mêmes plis.")
    ecart = m[metrique] - r[metrique]
    comptes = m["annees_entrainement"] >= annees_min
    gagnes = int((ecart[comptes] > 0).sum())
    return {"ecart_moyen_tous_plis": float(ecart.mean()), "plis_gagnes": gagnes, "plis_comptes": int(comptes.sum()),
            "retenu": bool(ecart.mean() > 0 and gagnes >= plis_gagnes_min)}


def tres_proche(scores_meilleur, scores_candidat, annees_min, ecart_types=1.0, metrique="pr_auc"):
    """Le candidat est-il indiscernable du meilleur ? Règle d'un écart-type, pli par pli.

    Sur les plis d'au moins annees_min années (population « toutes ») : écarts d = meilleur - candidat,
    écart moyen, erreur type = écart-type(d) / racine(nombre de plis). Très proche si l'écart moyen
    <= ecart_types x erreur type : des écarts qui changent de signe d'un pli à l'autre donnent une
    grande erreur type (on ne peut pas les départager) ; un meilleur qui gagne à chaque pli, une petite.
    Les plis se recouvrent (entraînements emboîtés) : les écarts ne sont pas indépendants, l'erreur
    type est approchée. Renvoie un dict : ecart_moyen, erreur_type, plis_gagnes_contre_meilleur, tres_proche.
    """
    def plis(s):
        s = s[(s["population"] == "toutes") & (s["annees_entrainement"] >= annees_min)]
        return s.set_index("pli")[metrique]
    m, c = plis(scores_meilleur), plis(scores_candidat)
    if list(m.index) != list(c.index):
        raise ValueError("Le meilleur et le candidat ne sont pas évalués sur les mêmes plis.")
    d = m - c
    erreur_type = float(d.std(ddof=1) / np.sqrt(len(d))) if len(d) > 1 else 0.0
    return {"ecart_moyen": float(d.mean()), "erreur_type": erreur_type,
            "plis_gagnes_contre_meilleur": int((d < 0).sum()),
            "tres_proche": bool(d.mean() <= ecart_types * erreur_type + 1e-12)}


def appliquer_remplacements(tableau, remplacees):
    """Expériences refaites (choix_modele.remplacees) : gardées au tableau, mais plus candidates.

    tableau : colonnes id, modele, candidat ; remplacees : {id remplacé: id qui compte}. Ajoute la
    colonne remplacee_par. Erreur si un remplacement change de modèle ; un remplacement dont une des
    deux expériences n'est pas (encore) dans le tableau est ignoré.
    """
    t = tableau.copy()
    t["remplacee_par"] = t["id"].map(remplacees or {})
    modele = t.set_index("id")["modele"]
    for ancien, nouveau in (remplacees or {}).items():
        if ancien in modele.index and nouveau in modele.index and modele[ancien] != modele[nouveau]:
            raise ValueError(f"{ancien} ({modele[ancien]}) ne peut pas être remplacée par {nouveau} ({modele[nouveau]}).")
    t.loc[t["remplacee_par"].isin(modele.index), "candidat"] = False
    return t


def appliquer_regle_du_passe(tableau, scores, annees_min, plis_gagnes_min, metrique="pr_auc"):
    """Variables du passé (docs/decisions.md, « Variables du passé ») : gardées pour un modèle seulement
    si elles le font mieux prédire que sans elles.

    tableau : colonnes id, modele, niveau, passe, candidat, remplacee_par. Chaque expérience avec passé
    est comparée à l'expérience sans passé du même modèle, au même niveau, non remplacée, sur les plis
    d'au moins annees_min années (population « toutes ») : passé gardé si le gain moyen est positif et
    si le passé gagne au moins plis_gagnes_min plis. Gardé : l'expérience sans passé est remplacée par
    celle avec passé (remplacee_par, plus candidate). Sinon : l'expérience avec passé n'est pas
    candidate. Sans expérience de comparaison : pas candidate. Plusieurs : erreur.
    Ajoute : compare_a, gain_du_passe, plis_gagnes_par_le_passe, passe_garde.
    """
    t = tableau.copy()
    for c in ("compare_a", "gain_du_passe", "plis_gagnes_par_le_passe", "passe_garde"):
        t[c] = None

    def plis(id_):
        s = scores[(scores["id"] == id_) & (scores["population"] == "toutes") & (scores["annees_entrainement"] >= annees_min)]
        return s.set_index("pli")[metrique]

    sans_passe = t[~t["passe"].astype(bool) & t["remplacee_par"].isna()]
    for i in t.index[t["passe"].astype(bool)]:
        paire = sans_passe[(sans_passe["modele"] == t.at[i, "modele"]) & (sans_passe["niveau"] == t.at[i, "niveau"])]
        if len(paire) > 1:
            raise ValueError(f"{t.at[i, 'id']} : plusieurs expériences sans passé à comparer : {paire['id'].tolist()}")
        if not len(paire):
            t.at[i, "candidat"] = False
            continue
        j = paire.index[0]
        avec, sans = plis(t.at[i, "id"]), plis(t.at[j, "id"])
        if list(avec.index) != list(sans.index):
            raise ValueError(f"{t.at[i, 'id']} et {t.at[j, 'id']} ne sont pas évaluées sur les mêmes plis.")
        gain = avec - sans
        garde = bool(gain.mean() > 0 and int((gain > 0).sum()) >= plis_gagnes_min)
        t.at[i, "compare_a"], t.at[i, "passe_garde"] = t.at[j, "id"], garde
        t.at[i, "gain_du_passe"], t.at[i, "plis_gagnes_par_le_passe"] = float(gain.mean()), int((gain > 0).sum())
        if garde:
            t.at[j, "remplacee_par"], t.at[j, "candidat"] = t.at[i, "id"], False
        else:
            t.at[i, "candidat"] = False
    return t


def choisir_modele_final(tableau, scores, annees_min, ecart_types, simplicite):
    """Modèle final, choisi sur la validation seulement (avant le test).

    tableau : une ligne par expérience (id, modele, candidat, pr_auc_validation, brier_validation) ;
    scores : scores pli par pli de ces expériences (colonne id) ; simplicite : listes de modèles,
    du plus simple au plus complexe. Parmi les candidats : le meilleur (PR-AUC moyenne de validation),
    ceux qui en sont très proches (tres_proche), puis le plus simple d'entre eux, puis le meilleur Brier.
    Renvoie (tableau complété : rang_simplicite, ecart_au_meilleur, erreur_type, plis_gagnes_contre_meilleur,
    tres_proche_du_meilleur, final ; id du modèle final, ou None s'il n'y a aucun candidat).
    """
    rang = {m: i + 1 for i, r in enumerate(simplicite) for m in r}
    t = tableau.copy()
    t["rang_simplicite"] = t["modele"].map(rang)
    for c in ("ecart_au_meilleur", "erreur_type", "plis_gagnes_contre_meilleur"):
        t[c] = np.nan
    t["tres_proche_du_meilleur"] = False
    t["final"] = False
    candidats = t[t["candidat"].astype(bool)]
    if not len(candidats):
        return t, None
    meilleur = candidats.loc[candidats["pr_auc_validation"].idxmax(), "id"]
    s_meilleur = scores[scores["id"] == meilleur]
    for i in candidats.index:
        r = tres_proche(s_meilleur, scores[scores["id"] == t.at[i, "id"]], annees_min, ecart_types)
        t.at[i, "ecart_au_meilleur"] = r["ecart_moyen"]
        t.at[i, "erreur_type"] = r["erreur_type"]
        t.at[i, "plis_gagnes_contre_meilleur"] = r["plis_gagnes_contre_meilleur"]
        t.at[i, "tres_proche_du_meilleur"] = r["tres_proche"]
    proches = t[t["tres_proche_du_meilleur"]]
    final = proches.sort_values(["rang_simplicite", "brier_validation", "pr_auc_validation"],
                                ascending=[True, True, False])["id"].iloc[0]
    t["final"] = t["id"] == final
    return t, final


def empreinte(chemin):
    """Empreinte md5 d'un fichier : même empreinte, mêmes données."""
    return hashlib.md5(chemin.read_bytes()).hexdigest()


def version_du_code(racine):
    """(commit court, code modifié non commité ?) ; (« inconnu », True) si git ne répond pas.

    Le code, c'est src/, scripts/ et config.yaml : un fichier modifié ou jamais commité y compte.
    """
    try:
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=racine, capture_output=True,
                                text=True, check=True).stdout.strip()
        etat = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all", "--", "src", "scripts",
                               "config.yaml"], cwd=racine, capture_output=True, text=True, check=True).stdout.strip()
        return commit, bool(etat)
    except (OSError, subprocess.CalledProcessError):
        return "inconnu", True


def ajouter_au_journal(dossier, experience, scores_par_pli, parametres):
    """Ajoute une expérience au journal, sans jamais rien effacer.

    dossier : resultats/06_modeles ; experience : une ligne du journal (dict, avec la clé « id ») ;
    scores_par_pli : sortie d'evaluer_par_pli ; parametres : paramètres appris (liste), écrits
    dans parametres/<id>.json. Refuse un identifiant déjà présent dans le journal ou les paramètres.
    """
    dossier.mkdir(parents=True, exist_ok=True)
    journal = dossier / FICHIER_JOURNAL
    deja = pd.read_csv(journal, dtype=str)["id"].tolist() if journal.exists() else []
    fichier_parametres = dossier / DOSSIER_PARAMETRES / f"{experience['id']}.json"
    if experience["id"] in deja or fichier_parametres.exists():
        raise ValueError(f"L'expérience {experience['id']} est déjà dans le journal : on n'efface ni ne remplace rien.")
    pd.DataFrame([experience]).to_csv(journal, mode="a", header=not journal.exists(), index=False)
    lignes = scores_par_pli.assign(id=experience["id"])[["id"] + list(scores_par_pli.columns)]
    fichier_scores = dossier / FICHIER_SCORES
    lignes.to_csv(fichier_scores, mode="a", header=not fichier_scores.exists(), index=False)
    fichier_parametres.parent.mkdir(exist_ok=True)
    fichier_parametres.write_text(json.dumps(parametres, ensure_ascii=False, indent=1), encoding="utf-8")
