"""Tests unitaires de src/evaluation.py, sur de petits exemples calculés à la main."""

import json

import numpy as np
import pandas as pd
import pytest

from src.evaluation import (ajouter_au_journal, appliquer_remplacements, chaine_des_duels, condition_brier, duel, bat_la_regle_naive, choisir_modele_final, evaluer_par_pli, resumer,
                            scores, tres_proche)

pytestmark = pytest.mark.unitaire


def test_scores_calcules_a_la_main():
    # y = 0, 0, 1, 1 ; p = 0,1 ; 0,4 ; 0,35 ; 0,8
    # ROC : 3 paires bien ordonnées sur 4 = 0,75.
    # PR-AUC : rangé par p décroissant -> 1 (précision 1, rappel 0,5), 0, 1 (précision 2/3, rappel 1) :
    #   0,5 x 1 + 0,5 x 2/3 = 0,8333.
    # Brier : (0,01 + 0,16 + 0,4225 + 0,04) / 4 = 0,158125 ; hasard à 0,5 : 0,25.
    s = scores([0, 0, 1, 1], [0.1, 0.4, 0.35, 0.8], p_hasard=0.5)
    assert s["roc_auc"] == pytest.approx(0.75)
    assert s["pr_auc"] == pytest.approx(5 / 6)
    assert s["brier"] == pytest.approx(0.158125)
    assert s["pr_auc_hasard"] == 0.5 and s["roc_auc_hasard"] == 0.5 and s["brier_hasard"] == pytest.approx(0.25)


def test_une_prediction_constante_vaut_le_hasard():
    y = [0, 0, 0, 1, 0, 1, 0, 0]
    s = scores(y, np.full(8, 0.3), p_hasard=0.3)
    assert s["pr_auc"] == pytest.approx(s["pr_auc_hasard"]) == pytest.approx(0.25)
    assert s["roc_auc"] == 0.5 and s["brier"] == pytest.approx(s["brier_hasard"])


def table_trois_annees():
    """2013, 2014, 2015 : 4 lignes par année, une sortie et un décrochage chaque année."""
    classe = ["stable", "stable", "decrochage", "sortie"] * 3
    return pd.DataFrame({"t": np.repeat([2013, 2014, 2015], 4), "classe": classe,
                         "y": [0 if c == "stable" else 1 for c in classe], "partie": "entrainement",
                         "x": [5.0, 4.0, 1.0, 2.0] * 3})


def plis_trois_annees():
    return [(np.arange(4), np.arange(4, 8)), (np.arange(8), np.arange(8, 12))]


def predire_petit_x(entr, val):
    """Score = opposé de x (plus petit, plus risqué), ramené entre 0 et 1 ; un paramètre « appris »."""
    return 1 / (1 + val["x"]), {"moyenne_x": float(entr["x"].mean())}


def test_evaluer_par_pli_trois_populations_et_parametres():
    s, parametres = evaluer_par_pli(table_trois_annees(), plis_trois_annees(), predire_petit_x)
    assert len(s) == 2 * 3
    assert s.set_index(["pli", "population"]).loc[(1, "decrochages"), "lignes"] == 3     # sans la sortie
    assert s.set_index(["pli", "population"]).loc[(1, "sorties"), "y1"] == 1
    # Brier seulement pour « toutes »
    assert s.loc[s.population == "toutes", "brier"].notna().all()
    assert s.loc[s.population != "toutes", "brier"].isna().all()
    # x sépare parfaitement : décrochage (x = 1) et sortie (x = 2) avant les stables (4 et 5)
    assert (s["roc_auc"] == 1.0).all()
    assert parametres == [{"pli": 1, "annee_validee": 2014, "moyenne_x": 3.0},
                          {"pli": 2, "annee_validee": 2015, "moyenne_x": 3.0}]
    assert s["annees_entrainement"].tolist() == [1, 1, 1, 2, 2, 2]


def test_evaluer_par_pli_refuse_le_test():
    table = table_trois_annees()
    table.loc[11, "partie"] = "test"
    with pytest.raises(ValueError, match="test"):
        evaluer_par_pli(table, plis_trois_annees(), predire_petit_x)


def test_resumer_sur_tous_les_plis_et_sur_ceux_d_au_moins_n_annees():
    s = pd.DataFrame({"population": "toutes", "annees_entrainement": [1, 2, 3, 4],
                      "pr_auc": [0.1, 0.2, 0.3, 0.5], "roc_auc": 0.6, "brier": 0.05})
    r = resumer(s, annees_min=3)
    assert r["pr_auc_4_plis"] == pytest.approx(0.275) and r["pr_auc_2_plis"] == pytest.approx(0.4)


def plis_scores(pr_auc):
    """7 plis comme les nôtres : 1 à 7 années d'entraînement."""
    return pd.DataFrame({"pli": range(1, 8), "population": "toutes", "annees_entrainement": range(1, 8),
                         "pr_auc": pr_auc})


def test_bat_la_regle_naive_moyenne_et_4_plis_sur_5():
    regle = plis_scores([0.10] * 7)
    # gagne les plis 3 à 6 (4 sur 5), perd le 7 ; moyenne : (0,05 + 0,05 + 4 x 0,12 + 0,08) / 7 > 0,10
    modele = plis_scores([0.05, 0.05, 0.12, 0.12, 0.12, 0.12, 0.08])
    r = bat_la_regle_naive(modele, regle, annees_min=3, plis_gagnes_min=4)
    assert r["plis_gagnes"] == 4 and r["plis_comptes"] == 5
    assert r["ecart_moyen_tous_plis"] == pytest.approx((0.66 / 7) - 0.10)
    assert r["retenu"] is False  # moyenne 0,0943 < 0,10 : refusé malgré 4 plis gagnés


def test_bat_la_regle_naive_retenu_et_refuse_si_trop_peu_de_plis_gagnes():
    regle = plis_scores([0.10] * 7)
    assert bat_la_regle_naive(plis_scores([0.11, 0.11, 0.11, 0.11, 0.11, 0.11, 0.09]), regle, 3, 4)["retenu"] is True
    # moyenne au-dessus (gros gain sur 2 plis), mais 2 plis gagnés sur 5 seulement
    assert bat_la_regle_naive(plis_scores([0.10, 0.10, 0.30, 0.30, 0.09, 0.09, 0.09]), regle, 3, 4)["retenu"] is False


def test_bat_la_regle_naive_refuse_des_plis_differents():
    with pytest.raises(ValueError, match="mêmes plis"):
        bat_la_regle_naive(plis_scores([0.1] * 7), plis_scores([0.1] * 7).iloc[:6], 3, 4)


def test_le_journal_ajoute_et_refuse_un_identifiant_deja_pris(tmp_path):
    s, parametres = evaluer_par_pli(table_trois_annees(), plis_trois_annees(), predire_petit_x)
    ajouter_au_journal(tmp_path, {"id": "E001", "modele": "essai"}, s, parametres)
    ajouter_au_journal(tmp_path, {"id": "E002", "modele": "essai"}, s, parametres)
    assert pd.read_csv(tmp_path / "journal_experiences.csv")["id"].tolist() == ["E001", "E002"]
    assert len(pd.read_csv(tmp_path / "scores_par_pli.csv")) == 2 * len(s)
    assert json.loads((tmp_path / "parametres" / "E002.json").read_text(encoding="utf-8"))[0]["moyenne_x"] == 3.0
    with pytest.raises(ValueError, match="E001"):
        ajouter_au_journal(tmp_path, {"id": "E001", "modele": "autre"}, s, parametres)
    assert len(pd.read_csv(tmp_path / "journal_experiences.csv")) == 2       # rien n'a été effacé


def test_brier_ramene_dans_0_1_mais_pas_les_aires():
    # Régression linéaire sur y : -0,2 et 1,3 sortent de [0 ; 1].
    # Brier sur (0 ; 1 ; 0,4 ; 0,6) avec y = 0, 1, 0, 1 : (0 + 0 + 0,16 + 0,16) / 4 = 0,08.
    s = scores([0, 1, 0, 1], [-0.2, 1.3, 0.4, 0.6], p_hasard=0.5)
    assert s["brier"] == pytest.approx(0.08)
    assert s["roc_auc"] == 1.0 and s["pr_auc"] == 1.0


def test_scores_d_entrainement_avec_un_seul_apprentissage():
    table = table_trois_annees()
    plis = [(np.arange(4), np.arange(4, 8)), (np.arange(8), np.arange(8, 12))]
    appels = []

    def predire(entr, val):
        appels.append((len(entr), len(val)))
        return -val["x"].to_numpy(), {}

    s, _ = evaluer_par_pli(table, plis, predire, entrainement_aussi=True)
    assert appels == [(4, 8), (8, 12)]       # validation puis entraînement, un appel par pli
    e = s[s["population"] == "toutes_entrainement"]
    assert e["lignes"].tolist() == [4, 8] and e["roc_auc"].tolist() == [1.0, 1.0]
    assert set(s["population"]) == {"toutes", "decrochages", "sorties", "toutes_entrainement"}
    assert len(s[s["population"] == "toutes"]) == 2


def plis_choix(id_, valeurs):
    """Scores de 5 plis comptés (3 à 7 années d'entraînement), population « toutes »."""
    return pd.DataFrame({"id": id_, "pli": range(3, 8), "annees_entrainement": range(3, 8),
                         "population": "toutes", "pr_auc": valeurs})


def test_tres_proche_quand_les_plis_changent_de_vainqueur():
    # Écarts 0,10 ; -0,10 ; 0,10 ; -0,10 ; 0,05 : moyenne 0,01 ; écart-type 0,1025 ; erreur type 0,0458.
    r = tres_proche(plis_choix("A", [0.20, 0.10, 0.20, 0.10, 0.20]), plis_choix("B", [0.10, 0.20, 0.10, 0.20, 0.15]), 3)
    assert r["ecart_moyen"] == pytest.approx(0.01) and r["erreur_type"] == pytest.approx(0.0458, abs=1e-4)
    assert r["tres_proche"] and r["plis_gagnes_contre_meilleur"] == 2


def test_pas_proche_quand_le_meilleur_gagne_a_chaque_pli():
    # Même écart moyen 0,01, mais à chaque pli : erreur type 0, le meilleur est vraiment meilleur.
    r = tres_proche(plis_choix("A", [0.20, 0.15, 0.18, 0.16, 0.21]), plis_choix("B", [0.19, 0.14, 0.17, 0.15, 0.20]), 3)
    assert r["ecart_moyen"] == pytest.approx(0.01) and r["erreur_type"] == pytest.approx(0, abs=1e-12)
    assert not r["tres_proche"]


def test_le_modele_final_est_le_plus_simple_des_tres_proches():
    # A (forêt) est le meilleur ; B (logistique) en est très proche et plus simple ; C (cart) gagne moins
    # partout ; D (lda) n'est pas candidat : ignoré, même s'il était meilleur.
    scores = pd.concat([plis_choix("A", [0.20, 0.10, 0.20, 0.10, 0.20]), plis_choix("B", [0.10, 0.20, 0.10, 0.20, 0.15]),
                        plis_choix("C", [0.15, 0.05, 0.15, 0.05, 0.15]), plis_choix("D", [0.9] * 5)])
    tableau = pd.DataFrame({"id": list("ABCD"), "modele": ["foret", "logistique", "cart", "lda"],
                            "candidat": [True, True, True, False], "pr_auc_validation": [0.16, 0.15, 0.11, 0.9],
                            "brier_validation": [0.05, 0.05, 0.05, 0.01]})
    t, final = choisir_modele_final(tableau, scores, 3, 1, [["logistique", "lda"], ["cart"], ["foret"]])
    assert final == "B"
    assert t.set_index("id")["tres_proche_du_meilleur"].to_dict() == {"A": True, "B": True, "C": False, "D": False}


def test_aucun_candidat_aucun_modele_final():
    tableau = pd.DataFrame({"id": ["A"], "modele": ["foret"], "candidat": [False], "pr_auc_validation": [0.2],
                            "brier_validation": [0.05]})
    assert choisir_modele_final(tableau, plis_choix("A", [0.2] * 5), 3, 1, [["foret"]])[1] is None


def test_une_experience_refaite_n_est_plus_candidate():
    tableau = pd.DataFrame({"id": ["E1", "E2", "E3"], "modele": ["lasso", "lasso", "ridge"], "candidat": True})
    t = appliquer_remplacements(tableau, {"E1": "E2"})
    assert t["candidat"].tolist() == [False, True, True] and t.loc[0, "remplacee_par"] == "E2"
    assert appliquer_remplacements(tableau.iloc[:1], {"E1": "E2"})["candidat"].tolist() == [True]   # E2 pas encore faite
    with pytest.raises(ValueError, match="ne peut pas"):
        appliquer_remplacements(tableau, {"E1": "E3"})


def plis_brier(id_, pr, brier):
    """Scores de 5 plis comptés avec la PR-AUC et le Brier."""
    return plis_choix(id_, pr).assign(brier=brier)


def test_duel_sur_une_mesure_ou_plus_petit_est_mieux():
    a, b = plis_brier("A", [0.2] * 5, [0.05] * 5), plis_brier("B", [0.2] * 5, [0.04, 0.04, 0.04, 0.04, 0.06])
    r = duel(b, a, 3, 4, "brier", plus_petit_mieux=True)
    assert r["gagne"] and r["plis_gagnes"] == 4 and r["gain_moyen"] == pytest.approx(0.006)
    assert not duel(a, b, 3, 4, "brier", plus_petit_mieux=True)["gagne"]
    assert not duel(a, a, 3, 4)["gagne"]                         # égalité : l'ancienne version reste


def test_chaine_des_duels():
    # lasso : niveau 2 battu (2 plis) ; passé gagnant au niveau 1 ; Platt gagnant au Brier -> bout E4.
    # foret : niveau 2 battu, passé testé seulement au niveau 2 -> bout E5 (niveau 1), étape manquante.
    # cart : pas candidat, jamais de Platt -> aucune étape manquante signalée. E0 : remplacée avant.
    pr_base, brier = [0.20] * 5, [0.05] * 5
    scores = pd.concat([
        plis_brier("E0", [0.9] * 5, brier), plis_brier("E1", pr_base, brier),
        plis_brier("E2", [0.25, 0.25, 0.1, 0.1, 0.1], brier),
        plis_brier("E3", [0.25, 0.25, 0.25, 0.25, 0.19], brier),
        plis_brier("E4", [0.25, 0.25, 0.25, 0.25, 0.19], [0.04] * 5),
        plis_brier("E5", pr_base, brier), plis_brier("E6", [0.19] * 5, brier), plis_brier("E7", [0.3] * 5, brier),
        plis_brier("E8", [0.1] * 5, brier)])
    tableau = pd.DataFrame({
        "id": [f"E{i}" for i in range(9)],
        "modele": ["lasso"] * 5 + ["foret"] * 3 + ["cart"],
        "niveau": [1, 1, 2, 1, 1, 1, 2, 2, 1], "passe": [False, False, False, True, True, False, False, True, False],
        "platt": [False, False, False, False, True, False, False, False, False],
        "candidat": [True] * 8 + [False], "remplacee_par": ["E1"] + [None] * 8})
    t = chaine_des_duels(tableau, scores, 3, 4).set_index("id")
    assert t[t["bout_de_chaine"]].index.tolist() == ["E4", "E5", "E8"]
    assert t["candidat"][t["candidat"]].index.tolist() == ["E4", "E5"]
    assert t.at["E1", "remplacee_par"] == "E4" and t.at["E2", "remplacee_par"] == "E4"
    assert t.at["E0", "remplacee_par"] == "E1"                   # remplacement d'avant gardé
    assert t.at["E2", "duel_gagne"] is False and t.at["E3", "duel_contre"] == "E1" and t.at["E3", "duel_gagne"]
    assert t.at["E4", "duel_mesure"] == "brier" and t.at["E4", "duel_contre"] == "E3"
    assert "passé" in t.at["E5", "etape_manquante"] and "Platt" in t.at["E5", "etape_manquante"]
    assert t.at["E7", "remplacee_par"] == "E5" and t.at["E8", "etape_manquante"] is None
    double = pd.concat([tableau, tableau.iloc[[1]].assign(id="E9")])
    with pytest.raises(ValueError, match="plusieurs"):
        chaine_des_duels(double, pd.concat([scores, plis_brier("E9", pr_base, brier)]), 3, 4)


def test_condition_brier_contre_le_hasard():
    scores = pd.concat([plis_brier("E001", [0.05] * 5, [0.050] * 5), plis_brier("A", [0.2] * 5, [0.047] * 5),
                        plis_brier("B", [0.2] * 5, [0.049, 0.049, 0.049, 0.051, 0.051]),
                        plis_brier("C", [0.2] * 5, [0.09] * 5)])
    tableau = pd.DataFrame({"id": ["A", "B", "C"], "candidat": [True, True, True]})
    t = condition_brier(tableau, scores, 3, 4).set_index("id")
    assert t["candidat"].to_dict() == {"A": True, "B": False, "C": False}
    assert t.at["B", "brier_plis_bat_hasard"] == 3 and t.at["A", "brier_gain_sur_hasard"] == pytest.approx(0.003)


def test_chaine_refait_le_duel_des_niveaux_avec_le_passe():
    # Sans passé, le niveau 2 perd (A2) ; avec passé, le niveau 2 (A4) bat le niveau 1 (A3) sur 5 plis -> bout A4.
    # Modèle B : même situation, mais le niveau 2 avec passé ne gagne que 2 plis -> bout B3 (niveau 1 avec passé).
    brier = [0.05] * 5
    scores = pd.concat([plis_brier("A1", [0.20] * 5, brier), plis_brier("A2", [0.19] * 5, brier),
                        plis_brier("A3", [0.22] * 5, brier), plis_brier("A4", [0.25] * 5, brier),
                        plis_brier("B1", [0.20] * 5, brier), plis_brier("B2", [0.19] * 5, brier),
                        plis_brier("B3", [0.22] * 5, brier), plis_brier("B4", [0.30, 0.30, 0.2, 0.2, 0.2], brier)])
    tableau = pd.DataFrame({"id": ["A1", "A2", "A3", "A4", "B1", "B2", "B3", "B4"], "modele": ["a"] * 4 + ["b"] * 4,
                            "niveau": [1, 2, 1, 2] * 2, "passe": [False, False, True, True] * 2, "platt": False,
                            "candidat": True, "remplacee_par": None})
    t = chaine_des_duels(tableau, scores, 3, 4).set_index("id")
    assert t[t["bout_de_chaine"]].index.tolist() == ["A4", "B3"]
    assert t.at["A4", "duel_niveau_passe_contre"] == "A3" and t.at["A4", "duel_niveau_passe_gagne"]
    assert t.at["B4", "duel_niveau_passe_plis_gagnes"] == 2 and t.at["B4", "remplacee_par"] == "B3"
