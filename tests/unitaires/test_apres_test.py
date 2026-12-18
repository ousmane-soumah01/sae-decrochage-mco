"""Tests des analyses d'après le test (src/apres_test.py), sur données fictives."""
import pandas as pd
import pytest

from src.apres_test import (comparer_journaux, courbe_de_gain, etapes_du_journal, groupes_d_erreur,
                            longueur_pour_trouver, matrice_de_confusion, ordre_de_risque)


def lignes():
    return pd.DataFrame({"fi": ["a", "b", "c", "d", "e", "f"], "y": [1, 0, 1, 0, 0, 1],
                         "p": [0.9, 0.8, 0.8, 0.1, 0.2, 0.05]})


def test_groupes_d_erreur():
    g = groupes_d_erreur([1, 1, 0, 0], [True, False, True, False])
    assert g.tolist() == ["trouve", "rate", "fausse_alerte", "stable_reconnu"]


def test_matrice_de_confusion_somme_et_signales():
    m = matrice_de_confusion([1, 1, 0, 0, 0], [True, False, True, True, False])
    assert m == {"trouve": 1, "rate": 1, "fausse_alerte": 2, "stable_reconnu": 1, "signales": 3}


def test_ordre_de_risque_departage_par_finess():
    assert ordre_de_risque(lignes(), "p")["fi"].tolist() == ["a", "b", "c", "e", "d", "f"]


def test_longueur_pour_trouver():
    d = lignes()
    assert longueur_pour_trouver(d, "p", 1 / 3) == 1       # 1 y = 1 : « a »
    assert longueur_pour_trouver(d, "p", 0.5) == 3         # ceil(1,5) = 2 : « a », « c » (après « b »)
    assert longueur_pour_trouver(d, "p", 1.0) == 6
    assert longueur_pour_trouver(d.assign(y=0), "p", 0.5) == 0


def test_courbe_de_gain():
    c = courbe_de_gain(lignes(), "p")
    assert c["part_trouvee"].tolist() == [1 / 3, 1 / 3, 2 / 3, 2 / 3, 2 / 3, 1.0]
    assert c["part_signalee"].iloc[-1] == 1.0


def journal(lignes):
    return pd.DataFrame([{"id": i, "modele": m, "reglages": r, "pr_auc_5_plis": p, "roc_auc_5_plis": 0.7,
                          "brier_5_plis": 0.05} for i, m, r, p in lignes])


def test_etapes_du_journal_retire_references_et_remplacees():
    j = journal([("E001", "hasard", '{"niveau": 1}', 0.05), ("E003", "lda", '{"niveau": 1}', 0.18),
                 ("E004", "lda", '{"niveau": 1, "passe": true, "platt": true}', 0.20),
                 ("E005", "lda", '{"niveau": 1, "passe": true, "platt": true}', 0.21)])
    e = etapes_du_journal(j, {"E004": "E005"})
    assert e["id"].tolist() == ["E003", "E005"]
    assert e[["passe", "platt"]].values.tolist() == [[False, False], [True, True]]
    with pytest.raises(ValueError, match="même étape"):
        etapes_du_journal(j)


def test_comparer_journaux_statuts():
    projet = etapes_du_journal(journal([("E003", "lda", '{"niveau": 1}', 0.18),
                                        ("E004", "knn", '{"niveau": 1}', 0.14)]))
    reprise = etapes_du_journal(journal([("E003", "lda", '{"niveau": 1}', 0.18),
                                         ("E004", "knn", '{"niveau": 1}', 0.15),
                                         ("E005", "lda", '{"niveau": 1, "passe": true}', 0.22)]))
    c = comparer_journaux(projet, reprise).set_index(["modele", "passe"])["statut"]
    assert c.to_dict() == {("knn", False): "différente", ("lda", False): "identique", ("lda", True): "nouvelle"}
