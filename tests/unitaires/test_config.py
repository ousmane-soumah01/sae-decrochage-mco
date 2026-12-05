"""Tests unitaires de src/config.py : chaque fonction est testée seule."""

import copy

import pytest
import yaml

from src.config import (
    charger_config,
    chemin_donnees,
    encodage_de_l_annee,
    racine_projet,
    verifier_config,
)

pytestmark = pytest.mark.unitaire

# Une petite configuration valide, indépendante du vrai config.yaml.
CONFIG_MINIMALE = {
    "projet": {"nom": "essai", "graine": 42},
    "donnees": {
        "fichier_sources": "donnees/sources_donnees_brutes.csv",
        "dossier_brutes": "donnees/brutes",
        "dossier_extraites": "donnees/extraites",
        "dossier_preparees": "donnees/preparees",
        "annee_debut": 2013,
        "annee_fin": 2025,
        "encodage_csv": "cp1252",
        "encodage_csv_utf8_a_partir_de": 2025,
        "separateur_csv": ";",
        "cle": ["fi", "an"],
        "tables": ["ID", "MCO"],
    },
    "activite": {
        "colonne_journees_complete": "jou_mco",
        "colonne_venues_partielle": "sejhp_mco",
        "colonne_sejours_0_jour": "sej0_mco",
        "poids_partielle": 0.5,
        "poids_sejours_0_jour": 0.5,
    },
    "perimetre": {"seuil_petits_etablissements": 1000, "capacite_mco_requise": True},
    "cible": {"reference": "moyenne_ponderee", "ecart_points": 15, "sortie_est_un_decrochage": True,
              "fermeture_en_cours_est_une_sortie": True,
              "compensation_min": 0.5, "retirer_restructurations": True,
              "reprise": {"active": True, "perte_min": 30, "part_perte_min": 1.0, "tolerance_absolue": 2,
                          "tolerance_relative": 0.1, "candidats_max": 6, "part_activite_min": 0.5}},
    "decoupage": {"passages_exclus": [2019, 2020], "annees_test": [2023, 2024], "annees_min_entrainement": 1,
                  "annees_min_choix_modele": 3, "plis_gagnes_min": 4},
    "choix_modele": {"ecart_types_proche": 1, "simplicite": [["logistique", "lda"], ["cart"], ["foret"]],
                     "remplacees": {"E001": "E002"}},
}


@pytest.fixture
def config():
    """Copie neuve de la configuration minimale pour chaque test."""
    return copy.deepcopy(CONFIG_MINIMALE)


# --- racine_projet ---

def test_racine_projet_contient_config_et_src():
    racine = racine_projet()
    assert (racine / "config.yaml").exists()
    assert (racine / "src" / "config.py").exists()


# --- verifier_config ---

def test_verifier_config_accepte_une_config_valide(config):
    verifier_config(config)          # ne doit rien lever


def test_verifier_config_refuse_autre_chose_qu_un_dictionnaire():
    with pytest.raises(ValueError, match="dictionnaire"):
        verifier_config(None)


def test_verifier_config_signale_une_section_manquante(config):
    del config["donnees"]
    with pytest.raises(ValueError, match="Section manquante.*donnees"):
        verifier_config(config)


def test_verifier_config_signale_une_cle_manquante(config):
    del config["donnees"]["tables"]
    with pytest.raises(ValueError, match="donnees.tables"):
        verifier_config(config)


def test_verifier_config_refuse_des_annees_inversees(config):
    config["donnees"]["annee_debut"] = 2025
    config["donnees"]["annee_fin"] = 2013
    with pytest.raises(ValueError, match="annee_debut"):
        verifier_config(config)


# --- charger_config ---

def test_charger_config_lit_un_fichier_valide(tmp_path, config):
    fichier = tmp_path / "config.yaml"
    fichier.write_text(yaml.safe_dump(config, allow_unicode=True), encoding="utf-8")
    assert charger_config(fichier)["donnees"]["annee_debut"] == 2013


def test_charger_config_signale_un_fichier_absent(tmp_path):
    with pytest.raises(FileNotFoundError):
        charger_config(tmp_path / "absent.yaml")


def test_charger_config_lit_le_vrai_config_du_projet():
    # Le config.yaml du dépôt doit toujours être valide.
    config = charger_config()
    assert config["donnees"]["annee_debut"] == 2013
    assert config["donnees"]["annee_fin"] == 2025
    assert config["donnees"]["cle"] == ["fi", "an"]
    assert config["activite"]["poids_partielle"] == 0.5
    assert config["perimetre"]["seuil_petits_etablissements"] == 1000
    assert config["cible"]["ecart_points"] == 15
    assert config["decoupage"]["annees_test"] == [2023, 2024]
    assert config["decoupage"]["passages_exclus"] == [2019, 2020]


# --- chemin_donnees ---

def test_chemin_donnees_renvoie_un_chemin_sous_la_racine(config):
    assert chemin_donnees(config, "dossier_brutes") == racine_projet() / "donnees" / "brutes"


def test_chemin_donnees_signale_une_cle_inconnue(config):
    with pytest.raises(KeyError):
        chemin_donnees(config, "dossier_inexistant")


# --- encodage_de_l_annee ---

@pytest.mark.parametrize("annee,encodage", [(2013, "cp1252"), (2024, "cp1252"), (2025, "utf-8")])
def test_encodage_de_l_annee_applique_la_configuration(config, annee, encodage):
    # La configuration minimale déclare cp1252, puis UTF-8 à partir de 2025.
    assert encodage_de_l_annee(config, annee) == encodage

@pytest.mark.parametrize("poids", [-0.1, 1.5])
def test_verifier_config_refuse_un_poids_hors_de_0_1(config, poids):
    config["activite"]["poids_partielle"] = poids
    with pytest.raises(ValueError, match="entre 0 et 1"):
        verifier_config(config)


def test_verifier_config_signale_une_cle_d_activite_manquante(config):
    del config["activite"]["poids_sejours_0_jour"]
    with pytest.raises(ValueError, match="activite.poids_sejours_0_jour"):
        verifier_config(config)

def test_verifier_config_refuse_un_seuil_nul(config):
    config["perimetre"]["seuil_petits_etablissements"] = 0
    with pytest.raises(ValueError, match="strictement positif"):
        verifier_config(config)

def test_verifier_config_refuse_une_reference_inconnue(config):
    config["cible"]["reference"] = "mediane"
    with pytest.raises(ValueError, match="reference inconnue"):
        verifier_config(config)

def test_verifier_config_refuse_un_ecart_nul(config):
    config["cible"]["ecart_points"] = 0
    with pytest.raises(ValueError, match="ecart_points"):
        verifier_config(config)

@pytest.mark.parametrize("valeur", [0, 1.5])
def test_verifier_config_refuse_une_compensation_hors_de_0_1(config, valeur):
    config["cible"]["compensation_min"] = valeur
    with pytest.raises(ValueError, match="compensation_min"):
        verifier_config(config)


def test_verifier_config_refuse_une_capacite_requise_qui_n_est_pas_vrai_ou_faux(config):
    config["perimetre"]["capacite_mco_requise"] = 1
    with pytest.raises(ValueError, match="capacite_mco_requise"):
        verifier_config(config)

def test_verifier_config_refuse_une_fermeture_qui_n_est_pas_vrai_ou_faux(config):
    config["cible"]["fermeture_en_cours_est_une_sortie"] = "oui"
    with pytest.raises(ValueError, match="fermeture_en_cours_est_une_sortie"):
        verifier_config(config)

def test_verifier_config_refuse_une_cle_de_reprise_manquante(config):
    del config["cible"]["reprise"]["candidats_max"]
    with pytest.raises(ValueError, match="candidats_max"):
        verifier_config(config)

@pytest.mark.parametrize("cle, valeur", [("part_perte_min", 1.5), ("part_activite_min", -0.1),
                                         ("perte_min", 0), ("candidats_max", 0)])
def test_verifier_config_refuse_une_reprise_hors_bornes(config, cle, valeur):
    config["cible"]["reprise"][cle] = valeur
    with pytest.raises(ValueError, match="reprise"):
        verifier_config(config)


# --- decoupage ---

@pytest.mark.parametrize("cle, annees", [("annees_test", [2025]), ("passages_exclus", [2012])])
def test_verifier_config_refuse_une_annee_de_decoupage_hors_periode(config, cle, annees):
    # 2025 n'a pas d'année suivante : ce n'est pas une année t possible
    config["decoupage"][cle] = annees
    with pytest.raises(ValueError, match=cle):
        verifier_config(config)

def test_verifier_config_refuse_une_annee_exclue_et_au_test(config):
    config["decoupage"]["annees_test"] = [2020, 2024]
    with pytest.raises(ValueError, match="2020"):
        verifier_config(config)

def test_verifier_config_refuse_un_test_vide(config):
    config["decoupage"]["annees_test"] = []
    with pytest.raises(ValueError, match="annees_test"):
        verifier_config(config)

def test_verifier_config_refuse_un_choix_sur_moins_d_annees_que_les_plis(config):
    config["decoupage"]["annees_min_choix_modele"] = 0
    with pytest.raises(ValueError, match="annees_min_choix_modele"):
        verifier_config(config)


def test_verifier_config_refuse_zero_annee_d_entrainement(config):
    config["decoupage"]["annees_min_entrainement"] = 0
    with pytest.raises(ValueError, match="annees_min_entrainement"):
        verifier_config(config)


def test_verifier_config_refuse_un_modele_a_deux_rangs_de_simplicite(config):
    config["choix_modele"]["simplicite"] = [["logistique", "cart"], ["cart"]]
    with pytest.raises(ValueError, match="plusieurs fois"):
        verifier_config(config)


def test_verifier_config_refuse_un_remplacement_en_chaine(config):
    config["choix_modele"]["remplacees"] = {"E001": "E002", "E002": "E003"}
    with pytest.raises(ValueError, match="remplacée"):
        verifier_config(config)


def test_le_vrai_config_range_chacun_des_modeles_une_fois():
    from src.modeles import catalogue
    rangs = charger_config()["choix_modele"]["simplicite"]
    assert sorted(m for r in rangs for m in r) == sorted(catalogue(42))
