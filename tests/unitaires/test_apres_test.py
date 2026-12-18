"""Tests des analyses d'après le test (src/apres_test.py), sur données fictives."""
import pandas as pd

from src.apres_test import courbe_de_gain, groupes_d_erreur, longueur_pour_trouver, matrice_de_confusion, ordre_de_risque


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
