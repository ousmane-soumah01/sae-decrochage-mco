"""Lecture et vérification des règles du projet (config.yaml).

Toutes les règles sont écrites une seule fois, dans config.yaml. Les autres
modules ne les réécrivent jamais : ils appellent charger_config().

Exemple :
    from src.config import charger_config, chemin_donnees
    config = charger_config()
    config["donnees"]["annee_debut"]            # 2013
    chemin_donnees(config, "dossier_brutes")    # <racine>/donnees/brutes
"""

from pathlib import Path

import yaml

# Sections et clés que config.yaml doit obligatoirement contenir.
CLES_OBLIGATOIRES = {
    "projet": ["nom", "graine"],
    "donnees": ["fichier_sources", "dossier_brutes", "dossier_extraites",
                "dossier_preparees", "annee_debut", "annee_fin",
                "encodage_csv", "encodage_csv_utf8_a_partir_de",
                "separateur_csv", "cle", "tables"],
    "activite": ["colonne_journees_complete", "colonne_venues_partielle",
                 "colonne_sejours_0_jour", "poids_partielle", "poids_sejours_0_jour"],
    "perimetre": ["seuil_petits_etablissements", "capacite_mco_requise"],
    "cible": ["reference", "ecart_points", "sortie_est_un_decrochage", "fermeture_en_cours_est_une_sortie",
              "compensation_min", "reprise", "retirer_restructurations"],
    "decoupage": ["passages_exclus", "annees_test", "annees_min_entrainement", "annees_min_choix_modele",
                  "plis_gagnes_min"],
    "choix_modele": ["ecart_types_proche", "simplicite", "remplacees"],
}

# Clés de cible.reprise (reprise des capacités par un autre site).
CLES_REPRISE = ["active", "perte_min", "part_perte_min", "tolerance_absolue", "tolerance_relative",
                "candidats_max", "part_activite_min"]

# Références d'évolution que le code sait calculer.
REFERENCES_CONNUES = {"moyenne_ponderee"}


def racine_projet():
    """Dossier racine du dépôt (celui qui contient config.yaml).

    Ce fichier est dans <racine>/src/ : la racine est le dossier parent de src/.
    Fonctionne quel que soit le dossier d'où l'on lance Python.
    """
    return Path(__file__).resolve().parent.parent


def verifier_config(config):
    """Vérifie que la configuration est complète et cohérente.

    Ne renvoie rien si tout va bien ; sinon lève ValueError avec un message
    qui dit exactement ce qui ne va pas.
    """
    if not isinstance(config, dict):
        raise ValueError("La configuration doit être un dictionnaire (config.yaml vide ?).")

    # 1. Présence des sections et des clés
    for section, cles in CLES_OBLIGATOIRES.items():
        if section not in config:
            raise ValueError(f"Section manquante dans config.yaml : « {section} ».")
        for cle in cles:
            if cle not in config[section]:
                raise ValueError(f"Clé manquante dans config.yaml : « {section}.{cle} ».")

    # 2. Années
    donnees = config["donnees"]
    if donnees["annee_debut"] >= donnees["annee_fin"]:
        raise ValueError("donnees.annee_debut doit être strictement avant donnees.annee_fin.")

    # 3. Poids de l'activité : entre 0 et 1
    for cle in ("poids_partielle", "poids_sejours_0_jour"):
        poids = config["activite"][cle]
        if not 0 <= poids <= 1:
            raise ValueError(f"activite.{cle} doit être entre 0 et 1 (valeur lue : {poids}).")

    # 4. Seuil des petits établissements : strictement positif
    if config["perimetre"]["seuil_petits_etablissements"] <= 0:
        raise ValueError("perimetre.seuil_petits_etablissements doit être strictement positif.")
    if not isinstance(config["perimetre"]["capacite_mco_requise"], bool):
        raise ValueError("perimetre.capacite_mco_requise doit valoir true ou false.")

    # 5. Référence connue
    if config["cible"]["reference"] not in REFERENCES_CONNUES:
        raise ValueError(f"cible.reference inconnue : « {config['cible']['reference']} » "
                         f"(possible : {sorted(REFERENCES_CONNUES)}).")
    if config["cible"]["ecart_points"] <= 0:
        raise ValueError("cible.ecart_points doit être strictement positif.")
    if not 0 < config["cible"]["compensation_min"] <= 1:
        raise ValueError("cible.compensation_min doit être dans ]0 ; 1].")
    if not isinstance(config["cible"]["fermeture_en_cours_est_une_sortie"], bool):
        raise ValueError("cible.fermeture_en_cours_est_une_sortie doit valoir true ou false.")
    reprise = config["cible"]["reprise"]
    manquantes = [cle for cle in CLES_REPRISE if cle not in reprise]
    if manquantes:
        raise ValueError(f"cible.reprise : clés manquantes : {manquantes}.")
    if reprise["perte_min"] <= 0 or reprise["candidats_max"] < 1 or reprise["tolerance_absolue"] < 0:
        raise ValueError("cible.reprise : perte_min > 0, candidats_max >= 1 et tolerance_absolue >= 0.")
    for cle in ("part_perte_min", "tolerance_relative", "part_activite_min"):
        if not 0 <= reprise[cle] <= 1:
            raise ValueError(f"cible.reprise.{cle} doit être entre 0 et 1.")

    # 6. Découpage : années t possibles (la dernière année n'a pas de t+1), test et exclusions séparés
    decoupage = config["decoupage"]
    annees_t = range(donnees["annee_debut"], donnees["annee_fin"])
    for cle in ("passages_exclus", "annees_test"):
        hors = [a for a in decoupage[cle] if a not in annees_t]
        if hors:
            raise ValueError(f"decoupage.{cle} : années hors de {annees_t.start}-{annees_t.stop - 1} : {hors}.")
    if not decoupage["annees_test"]:
        raise ValueError("decoupage.annees_test ne doit pas être vide.")
    communes = sorted(set(decoupage["passages_exclus"]) & set(decoupage["annees_test"]))
    if communes:
        raise ValueError(f"decoupage : années à la fois exclues et au test : {communes}.")
    if decoupage["annees_min_entrainement"] < 1:
        raise ValueError("decoupage.annees_min_entrainement doit valoir au moins 1.")
    if decoupage["annees_min_choix_modele"] < decoupage["annees_min_entrainement"]:
        raise ValueError("decoupage.annees_min_choix_modele doit valoir au moins annees_min_entrainement.")
    if decoupage["plis_gagnes_min"] < 0:
        raise ValueError("decoupage.plis_gagnes_min doit être positif ou nul.")

    # 7. Choix du modèle : un nombre d'erreurs types positif, des rangs de simplicité sans doublon
    choix = config["choix_modele"]
    if choix["ecart_types_proche"] < 0:
        raise ValueError("choix_modele.ecart_types_proche doit être positif ou nul.")
    rangs = choix["simplicite"]
    if not rangs or not all(isinstance(r, list) and r for r in rangs):
        raise ValueError("choix_modele.simplicite : une liste de listes de modèles, non vides.")
    tous = [m for r in rangs for m in r]
    doublons = sorted({m for m in tous if tous.count(m) > 1})
    if doublons:
        raise ValueError(f"choix_modele.simplicite : modèles présents plusieurs fois : {doublons}.")
    remplacees = choix["remplacees"] or {}
    if not isinstance(remplacees, dict):
        raise ValueError("choix_modele.remplacees : un dictionnaire « expérience remplacée: expérience qui compte ».")
    if set(remplacees) & set(remplacees.values()):
        raise ValueError("choix_modele.remplacees : une expérience qui compte ne peut pas être elle-même remplacée.")


def charger_config(chemin=None):
    """Lit config.yaml, le vérifie et le renvoie sous forme de dictionnaire.

    chemin : chemin d'un fichier de configuration ; par défaut <racine>/config.yaml.
    """
    chemin = Path(chemin) if chemin is not None else racine_projet() / "config.yaml"
    if not chemin.exists():
        raise FileNotFoundError(f"Fichier de configuration introuvable : {chemin}")
    with open(chemin, encoding="utf-8") as fichier:
        config = yaml.safe_load(fichier)
    verifier_config(config)
    return config


def chemin_donnees(config, cle):
    """Chemin complet d'un fichier ou dossier de données déclaré dans config.yaml.

    cle : « dossier_brutes », « dossier_extraites », « dossier_preparees »
          ou « fichier_sources ».
    """
    if cle not in config["donnees"]:
        raise KeyError(f"donnees.{cle} n'existe pas dans config.yaml.")
    return racine_projet() / config["donnees"][cle]


def encodage_de_l_annee(config, annee):
    """Encodage des CSV de la SAE pour une année, tel que déclaré dans config.yaml.

    donnees.encodage_csv avant donnees.encodage_csv_utf8_a_partir_de, UTF-8 à partir
    de cette année. Ces valeurs sont démontrées fichier par fichier par
    scripts/01_extraire.py (src.qualite.encodages_valides).
    """
    donnees = config["donnees"]
    if annee >= donnees["encodage_csv_utf8_a_partir_de"]:
        return "utf-8"
    return donnees["encodage_csv"]
