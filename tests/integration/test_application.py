"""L'application s'ouvre sans erreur et redonne les nombres du test."""

from pathlib import Path

import pytest

AppTest = pytest.importorskip("streamlit.testing.v1").AppTest
pytestmark = pytest.mark.integration
APP = Path(__file__).resolve().parents[2] / "app" / "app.py"


def ouvrir(page=None):
    app = AppTest.from_file(str(APP), default_timeout=60).run()
    if page:
        app.switch_page(f"pages/{page}.py").run()
    assert not app.exception
    return app


def test_accueil():
    assert [m.value for m in ouvrir().metric] == ["0,174", "50 sur 143", "17,9 %"]


def test_liste_de_10_pourcent():
    assert [m.value for m in ouvrir("liste").metric] == ["50 sur 143", "43 sur 143", "≈ 14 sur 143"]


@pytest.mark.parametrize("part", [1, 20, 100])
def test_liste_toutes_longueurs(part):
    app = ouvrir("liste")
    app.slider[0].set_value(part).run()
    assert not app.exception
    if part == 100:
        assert app.metric[0].value == "143 sur 143"


def test_modeles():
    app = ouvrir("modeles")
    tableau = app.dataframe[0].value.set_index("Modèle")
    assert len(tableau) == 16
    attendu = {"LDA avec rétrécissement (modèle final)": ("0,225", 156, "0,174", 50), "Bagging": ("0,201", 140, "0,192", 51),
               "Référence : taille seule": ("0,131", 92, "0,149", 43), "Référence : hasard": ("0,054", 38, "0,051", 14)}
    for modele, valeurs in attendu.items():
        assert tuple(tableau.loc[modele]) == valeurs
    app.selectbox[1].set_value("Ridge").run()
    assert not app.exception


@pytest.mark.parametrize("groupe", ["Statut", "Taille", "Région"])
def test_robustesse(groupe):
    app = ouvrir("robustesse")
    app.button_group[0].set_value([groupe]).run()
    assert not app.exception
