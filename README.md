<div align="center">

# Décrochage d'activité MCO

**Prévoir, un an à l'avance, qu'un établissement de santé va nettement perdre de l'activité<br/>en médecine, chirurgie et obstétrique.**

[![Python](https://img.shields.io/badge/python-3.14-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-1.7-F7931E?logo=scikitlearn&logoColor=white)](https://scikit-learn.org/)
[![Tests](https://img.shields.io/badge/tests-270%20réussis-2EA44F?logo=pytest&logoColor=white)](tests/)
[![Licence du code](https://img.shields.io/badge/code-MIT-green)](LICENSE)
[![Licence des données](https://img.shields.io/badge/données-Licence%20Ouverte%202.0-blue)](https://www.etalab.gouv.fr/licence-ouverte-open-licence/)

Projet de machine learning · M2, UE « ML & IA fiable » · **Ousmane SOUMAH** et **Adrien LAUZE**

[La question](#la-question) · [Résultats](#résultats) · [Méthode](#une-méthode-vérifiable) · [Démarrage](#démarrage-rapide) · [Documentation](#documentation)

</div>

---

## En bref

| | |
|---|---|
| **Données** | SAE de la DREES, 2013 à 2025, établissements de santé de toute la France |
| **Unité** | un établissement (FINESS géographique) et une année *t* |
| **Cible** | décrochage de l'activité MCO entre *t* et *t+1* (y = 1 pour 5,2 % des lignes d'entraînement) |
| **Entraînement** | 11 587 lignes, années *t* 2013-2018, 2021, 2022 |
| **Modèles** | 19 modèles comparés, 79 expériences au journal |
| **Modèle final** | analyse discriminante linéaire avec rétrécissement, variables du passé, calibration de Platt (E069) |
| **Test** | 2023-2024 (2 796 lignes, 143 décrochages), lancé une seule fois le 05/12/2026 |
| **Résultat** | PR-AUC 0,174 au test, contre 0,149 pour la taille seule et 0,051 pour le hasard |

## La question

Chaque année, certains établissements voient leur activité MCO chuter bien plus vite que celle du reste de la France. Le projet cherche à **repérer ces établissements un an avant**, à partir de ce qu'ils déclarent dans la *Statistique annuelle des établissements de santé* (SAE).

## La cible

Pour chaque établissement et chaque année *t*, on regarde s'il **décroche** en *t+1* :

| Règle | Choix |
|---|---|
| **Activité** | journées d'hospitalisation complète + 0,5 × (venues de partielle + séjours de 0 jour), en journées-équivalentes |
| **Établissements étudiés** | au moins 1 000 journées-équivalentes et des lits ou des places MCO en *t* |
| **Référence** | évolution de l'activité MCO de toute la France, pondérée par l'activité |
| **Décrochage** | évolution de l'établissement inférieure à la référence − 15 points |
| **Sortie** | établissement absent ou sans activité en *t+1* : compte comme un décrochage |
| **Restructuration probable** | baisse retrouvée ailleurs dans le groupe, fusion ou scission déclarée, ou capacités reprises par un autre site : mise à part |

> [!NOTE]
> Chaque règle est justifiée, chiffres à l'appui, dans [`docs/decisions.md`](docs/decisions.md). Les valeurs se règlent dans [`config.yaml`](config.yaml), sans toucher au code.

## Résultats

**Au test** (2023-2024, lancé une seule fois), moyenne des deux années, avec l'intervalle bootstrap à 95 % par établissement :

| Modèle | PR-AUC test | ROC-AUC test | Brier test | PR-AUC validation |
|---|--:|--:|--:|--:|
| Hasard (E001) | 0,0511 | 0,5000 | 0,0485 | 0,0537 |
| Règle naïve : l'activité seule (E002) | 0,1492 | 0,7666 | 0,0463 | 0,1314 |
| **Modèle final (E069)** | **0,1736** [0,136 ; 0,238] | **0,7843** | **0,0468** | 0,2254 |

La PR-AUC, adaptée à une cible rare, est la mesure principale. La validation est la moyenne des 5 plis d'au moins 3 années d'apprentissage.

- **Le modèle repère réellement les établissements à risque** : parmi les 10 % qu'il juge les plus à risque, 17 à 19 % décrochent vraiment l'année suivante, contre 5 % en moyenne ; ils regroupent environ 35 % des décrochages de l'année.
- **Il bat la taille seule**, en 2023, en 2024 et sur les 15 définitions de la cible testées, **mais l'écart n'est pas significatif** : +0,024, intervalle [−0,011 ; 0,069].
- **Il bat nettement le hasard** : 3,4 fois sa PR-AUC.
- **La validation était optimiste** (0,225 contre 0,174), comme annoncé avant le test : le modèle retenu est le meilleur de 77 essais. Au test, les dix meilleurs candidats sont entre 0,174 et 0,192 : la limite tient aux données plus qu'au modèle.

> [!IMPORTANT]
> La plupart des décrochages restent imprévisibles avec la seule SAE. Le modèle est un outil de repérage (resserrer une liste à surveiller), pas de diagnostic. Bilan complet, fiabilité, sous-groupes et limites : [`docs/decisions.md`](docs/decisions.md), bloc « Bilan du test ».

## Une méthode vérifiable

| Garantie | Comment |
|---|---|
| **Pas de fuite dans le temps** | variables connues en *t* seulement ; découpage par années ; passages Covid (2019, 2020) analysés à part |
| **Test protégé** | lancé une seule fois par `scripts/12_test.py`, qui refuse un second lancement ou du code non commité |
| **Expériences traçables** | journal en ajout seul : chaque expérience garde son commit, l'empreinte de la table et ses scores pli par pli |
| **Choix fixé d'avance** | battre la règle naïve sur au moins 4 des 5 plis, règle d'un écart-type, ordre de simplicité |
| **Modèle reproductible** | réapprentissage contrôlé sur le pli 7 avant tout enregistrement ; empreinte md5 de chaque modèle |
| **Robustesse prévue** | 15 définitions de la cible et des lignes évaluées, bootstrap par établissement, sous-groupes, calibration |
| **Données sources** | jamais versionnées ; adresses et md5 vérifiés au téléchargement |

## Les données

| | |
|---|---|
| **Source** | DREES, *Statistique annuelle des établissements de santé* (SAE), bases statistiques |
| **Période** | 2013 à 2025 |
| **Tables utilisées** | ID, MCO, MCOPED, MCOGER, MCOAVC, URGENCES, SSR (SMR en 2025) |
| **Licence** | Licence Ouverte v2.0 (Etalab) |

> [!IMPORTANT]
> Les données ne sont **pas** dans le dépôt. Leurs adresses et leurs empreintes md5 sont dans [`donnees/sources_donnees_brutes.csv`](donnees/sources_donnees_brutes.csv) : le premier script les télécharge et vérifie chaque archive.

## Démarrage rapide

```bash
git clone https://github.com/ousmane-soumah01/sae-decrochage-mco.git
cd sae-decrochage-mco
python -m pip install -r requirements.txt
```

L'ACP normée (`scripts/07_acp.Rmd`) demande aussi R, avec les paquets `rmarkdown`, `FactoMineR`, `factoextra`, `ggplot2`, `ggrepel` et `reticulate` :

```r
install.packages(c("rmarkdown", "FactoMineR", "factoextra", "ggplot2", "ggrepel", "reticulate"))
```

Puis, depuis la racine du dépôt, dans l'ordre :

```bash
python scripts/00_telecharger.py     # télécharge les 13 archives (~290 Mo) et vérifie leur md5
python scripts/01_extraire.py        # extrait les tables utiles, prouve l'encodage de chaque fichier
python scripts/02_audit_qualite.py   # audit : colonnes, manquants, types, clés, cohérence
python scripts/03_panel.py           # panel : une ligne par établissement et par année
python scripts/04_preanalyse.py      # pré-analyse des règles de la cible et du découpage
python scripts/05_table_modelisation.py  # table de modélisation : une ligne par passage évalué
python scripts/06_dictionnaire.py    # dictionnaire des colonnes du panel
python scripts/07_exploration.py     # exploration des variables, sur l'entraînement seulement
Rscript -e "rmarkdown::render('scripts/07_acp.Rmd', output_dir = 'resultats/03_exploration', output_file = 'acp_normee.html')"  # ACP normée (R)
python scripts/08_references.py      # références à battre (hasard, règle naïve) dans le journal
python scripts/09_cases_vides.py     # cases vides : mécanisme, méthodes comparées, règle retenue (~25 min)
python scripts/10_modeles.py --famille parametriques --niveau 1   # modèles, une famille ou un modèle à la fois
python scripts/11_reapprendre.py     # réapprentissage des candidats sur tout l'entraînement, modèle final E069
python -m pytest                     # tests unitaires et d'intégration
```

Chaque script dit, en tête de fichier, ce qu'il lit et ce qu'il produit.

> [!WARNING]
> `scripts/12_test.py` évalue le modèle final sur le test (2023-2024). Il a été lancé **une seule fois**, le 05/12/2026 ; il refuse désormais de tourner, car le test a déjà été lancé (`resultats/06_test/test_fait.json`). Il refuse aussi du code non commité ou un modèle qui ne correspond pas à son empreinte. Ses résultats sont dans `resultats/06_test/`, `resultats/07_equite_regions/` et `resultats/08_interpretation/`.

Après le test, pour information (relit les probabilités enregistrées, ne relance pas le test) :

```bash
python scripts/13_apres_test.py      # matrices de confusion, longueur de liste, profils des erreurs, variantes
python scripts/14_reprise_depuis_zero.py --reprise <dossier>   # reprise depuis zéro comparée au projet (validation)
```

## La chaîne de traitement

```mermaid
flowchart TD
    A["00 · Télécharger<br/>archives + md5"] --> B["01 · Extraire<br/>encodages prouvés"]
    B --> C["02 · Audit<br/>qualité des données"]
    C --> D["03 · Panel<br/>établissement × année"]
    D --> E["04 · Pré-analyse<br/>cible et découpage"]
    D --> F["06 · Dictionnaire<br/>des colonnes"]
    E --> G["05 · Table de modélisation<br/>passages évalués × variables en t"]
    G --> H["07 · Exploration<br/>entraînement seulement"]
    G --> I["08 · Références<br/>journal des expériences"]
    G --> J["09 · Cases vides<br/>méthodes comparées"]
    I --> K["10 · Modèles<br/>niveaux 1 et 2, passé, Platt"]
    J --> K
    K --> L["11 · Réapprentissage<br/>candidats, modèle final"]
    L --> M["12 · Test<br/>une seule fois"]
```

## Organisation du dépôt

```text
sae-decrochage-mco/
├── config.yaml          paramètres du projet (années, seuils, règles de la cible)
├── donnees/             liste des sources ; brutes/, extraites/, preparees/ non versionnés
├── src/                 fonctions réutilisables : chargement, qualité, nettoyage, activité, cible, découpage,
│                        variables, cases vides, évaluation, modèles, test final, variantes de la cible
├── scripts/             étapes numérotées, à lancer dans l'ordre
├── tests/
│   ├── unitaires/       une fonction à la fois
│   └── integration/     la chaîne de bout en bout
├── modeles/             modèles réappris (joblib) ; seul le modèle final E069 est versionné
├── resultats/           tableaux et figures produits par les scripts, rangés par étape
└── docs/                décisions, nettoyage, dictionnaire
```

## Documentation

| Document | Contenu |
|---|---|
| [`docs/decisions.md`](docs/decisions.md) | chaque choix de méthode (données, cible, découpage, évaluation, variables, choix du modèle, test), sa justification, et des définitions en phrases simples (FINESS, entité juridique, fusion, scission…) |
| [`docs/nettoyage_donnees.md`](docs/nettoyage_donnees.md) | résultats de l'audit et règles de nettoyage appliquées |
| [`docs/dictionnaire.md`](docs/dictionnaire.md) | chaque colonne du panel : définition DREES, unité, source, règle, cases vides |

## Avancement

- [x] Données : téléchargement, extraction, encodages, audit de qualité
- [x] Panel : nettoyage, identité, région actuelle, indicateurs
- [x] Règles de la cible, avec leur pré-analyse
- [x] Dictionnaire des colonnes du panel
- [x] Découpage dans le temps et règles d'évaluation
- [x] Table de modélisation, exploration et variables
- [x] Journal des expériences et références à battre (hasard, règle naïve)
- [x] Cases vides : mécanisme, méthodes comparées, règle retenue
- [x] Modèles : 79 expériences au journal, choix sur 5 plis de validation
- [x] Modèle final E069, réappris sur tout l'entraînement
- [x] Préparation du test : mesures, bootstrap, fiabilité, sous-groupes, variantes de la cible
- [x] Test final, lancé une seule fois, et son bilan
- [ ] Application et rapport

## Licence

Code sous licence [MIT](LICENSE). Données : DREES, Licence Ouverte v2.0 (Etalab).
