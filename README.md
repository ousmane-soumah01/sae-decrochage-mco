<div align="center">

# Décrochage d'activité MCO

**Prévoir, un an à l'avance, qu'un établissement de santé va nettement perdre de l'activité<br/>en médecine, chirurgie et obstétrique.**

[![Python](https://img.shields.io/badge/python-3.14-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-1.7-F7931E?logo=scikitlearn&logoColor=white)](https://scikit-learn.org/)
[![Tests](https://img.shields.io/badge/tests-286%20réussis-2EA44F?logo=pytest&logoColor=white)](tests/)
[![Licence du code](https://img.shields.io/badge/code-MIT-green)](LICENSE)
[![Licence des données](https://img.shields.io/badge/données-Licence%20Ouverte%202.0-blue)](https://www.etalab.gouv.fr/licence-ouverte-open-licence/)

Projet de machine learning · M2, UE « ML & IA fiable » · **Ousmane SOUMAH** et **Adrien LAUZE**

[Résultats](#résultats) · [Démarche](#la-démarche--de-77-essais-à-un-modèle) · [Robustesse](#robustesse) · [Reproduire](#reproduire) · [Où trouver quoi](#où-trouver-quoi)

</div>

---

## En bref

| | |
|---|---|
| **Question** | repérer, un an avant, les établissements dont l'activité MCO va chuter nettement plus vite que celle de la France |
| **Données** | SAE de la DREES, 2013 à 2025, établissements de santé de toute la France |
| **Unité** | un établissement (FINESS géographique) et une année *t* |
| **Cible** | décrochage de l'activité MCO entre *t* et *t+1* (y = 1 pour 5,2 % des lignes d'entraînement) |
| **Protocole** | découpage par années : entraînement 2013-2018, 2021, 2022 (11 587 lignes, 5 plis de validation) ; test 2023-2024, lancé une seule fois |
| **Modèles** | 19 modèles de 5 familles, 77 expériences au journal, comparés à deux références : le hasard et la taille seule |
| **Modèle final** | analyse discriminante linéaire avec rétrécissement, variables du passé, calibration de Platt (E069) |
| **Résultat** | PR-AUC 0,174 au test, contre 0,149 pour la taille seule et 0,051 pour le hasard |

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

Les variables ne décrivent que l'année *t* et les années d'avant : la cible regarde l'avenir, les variables jamais. Chaque règle est justifiée, chiffres à l'appui, dans [`docs/decisions.md`](docs/decisions.md) ; les valeurs se règlent dans [`config.yaml`](config.yaml).

## Résultats

**Au test** (2023-2024, lancé une seule fois), moyenne des deux années, intervalle bootstrap à 95 % par établissement :

| Modèle | PR-AUC test | ROC-AUC test | Brier test | PR-AUC validation |
|---|--:|--:|--:|--:|
| Hasard (E001) | 0,0511 | 0,5000 | 0,0485 | 0,0537 |
| Règle naïve : la taille seule (E002) | 0,1492 | 0,7666 | 0,0463 | 0,1314 |
| **Modèle final (E069)** | **0,1736** [0,136 ; 0,238] | **0,7843** | **0,0468** | 0,2254 |

La PR-AUC, adaptée à une cible rare (5 % de y = 1), est la mesure principale.

<p align="center">
  <img src="resultats/09_apres_test/figures/matrices_de_confusion.png" width="100%" alt="Matrices de confusion au test : E069, hasard, règle naïve"/>
</p>

- **Le modèle repère réellement les établissements à risque.** Parmi les 10 % qu'il juge les plus à risque chaque année, 17,9 % décrochent, contre 5,1 % en moyenne : il trouve 50 des 143 décrochages, la taille seule 43, le hasard environ 14.
- **La liste se règle selon l'usage.** Pour trouver la moitié des décrochages, il suffit de suivre 17,7 % des établissements ; pour les trois quarts, 35,7 %.
- **Il bat nettement le hasard** : 3,4 fois sa PR-AUC ; l'écart (+0,122) a un intervalle à 95 % [0,088 ; 0,184] qui exclut 0.
- **Il bat aussi la taille seule** en 2023, en 2024 et sur les 15 définitions de la cible testées ; sur deux années de test, l'écart (+0,024) reste dans l'intervalle d'incertitude [−0,011 ; 0,069].
- **Ce qu'il a appris** : les établissements repérés sont surtout petits, sans chirurgie ni urgences, avec des séjours longs, et ont déjà commencé à baisser. Les décrochages manqués touchent des établissements plus grands au passé calme, que nos variables ne distinguent pas clairement.
- **La validation était plus haute que le test** (0,225 contre 0,174), comme annoncé avant le test : le modèle retenu est le meilleur de 77 essais. Le test est au niveau des deux dernières années validées (0,172 en moyenne) : la baisse apparaît entre 2018 et 2021 et touche les 14 candidats, alors que la taille seule reste stable. Au test, les 11 premiers candidats, dont E069, sont entre 0,174 et 0,192 : la limite tient aux données plus qu'au modèle.

<p align="center">
  <img src="resultats/09_apres_test/figures/courbe_de_gain.png" width="62%" alt="Part des décrochages trouvés selon la longueur de la liste"/>
</p>

> [!IMPORTANT]
> Le modèle est un outil de repérage, pour resserrer une liste d'établissements à suivre, pas un outil de diagnostic. Bilan complet : [`docs/decisions.md`](docs/decisions.md), blocs « Bilan du test » et « Après le test, pour information ».

## La démarche : de 77 essais à un modèle

Chaque règle de choix est écrite dans [`docs/decisions.md`](docs/decisions.md) avant d'être appliquée, et toutes ont été fixées avant le test.

```mermaid
flowchart LR
    A["19 modèles<br/>5 familles"] --> B["77 expériences<br/>journal en ajout seul"]
    B --> C["chaîne des duels<br/>niveau 1 → réglages → passé → Platt<br/>gagner sur ≥ 4 plis sur 5"]
    C --> D["14 candidats<br/>battent la taille seule<br/>et le hasard (Brier)"]
    D --> E["E069<br/>meilleure PR-AUC ;<br/>à moins d'une erreur type,<br/>le plus simple"]
    E --> F["test 2023-2024<br/>une seule fois"]
```

| Étape | Règle | Preuve |
|---|---|---|
| Références | le hasard et la taille seule, dans le même journal que les modèles | [`resultats/04_references/`](resultats/04_references/) |
| Expériences | chaque essai garde son commit, l'empreinte de la table et ses scores pli par pli | [`journal_experiences.csv`](resultats/06_modeles/journal_experiences.csv), [`scores_par_pli.csv`](resultats/06_modeles/scores_par_pli.csv) |
| Versions d'un modèle | une version plus élaborée ne remplace la précédente que si elle gagne en moyenne et sur au moins 4 plis sur 5 | [`diagnostic_modeles.csv`](resultats/06_modeles/tableaux/diagnostic_modeles.csv) |
| Candidats | battre la taille seule (PR-AUC) et le hasard (Brier), en moyenne et sur au moins 4 plis sur 5 | idem |
| Modèle final | le plus haut score ; parmi les modèles à moins d'une erreur type de l'écart, calculée pli par pli, le plus simple | idem, colonne `final` |
| Réapprentissage | contrôlé sur le pli 7 avant enregistrement ; empreinte md5 du modèle | [`resultats/07_reapprentissage/`](resultats/07_reapprentissage/) |
| Test | lancé une seule fois ; le script refuse un second lancement, du code non commité ou un modèle modifié | [`test_fait.json`](resultats/06_test/test_fait.json) |

**Les 14 candidats, en validation et au test (pour information)**, dans l'ordre du choix. Trouvés : décrochages parmi les 10 % jugés les plus à risque chaque année, sur 383 en validation (5 années) et sur 143 au test (2 années).

| Candidat | PR-AUC validation | Trouvés validation | PR-AUC test | Trouvés test |
|---|--:|--:|--:|--:|
| **E069 · LDA avec rétrécissement (modèle final)** | **0,2254** | **156** | **0,174** | **50** |
| E046 · ElasticNet | 0,2199 | 141 | 0,180 | 52 |
| E045 · Lasso | 0,2185 | 143 | 0,181 | 52 |
| E044 · Ridge | 0,2180 | 139 | 0,182 | 53 |
| E068 · LDA | 0,2165 | 148 | 0,181 | 52 |
| E040 · régression linéaire | 0,2165 | 148 | 0,181 | 52 |
| E041 · logistique | 0,2123 | 141 | 0,181 | 53 |
| E050 · gradient boosting | 0,2009 | 151 | 0,190 | 49 |
| E052 · bagging | 0,2007 | 140 | 0,192 | 51 |
| E076 · forêt aléatoire | 0,1995 | 137 | 0,174 | 46 |
| E077 · AdaBoost | 0,1911 | 143 | 0,176 | 47 |
| E049 · ACP + Parzen | 0,1638 | 126 | 0,143 | 41 |
| E073 · Parzen | 0,1619 | 131 | 0,116 | 35 |
| E011 · ACP + k voisins | 0,1439 | 121 | 0,136 | 38 |
| *Règle naïve : la taille seule (E002)* | *0,1314* | *92* | *0,149* | *43* |
| *Hasard (E001)* | *0,0537* | *≈ 38 (attendu)* | *0,051* | *≈ 14 (attendu)* |

**E069 a été choisi en validation, où il est premier à la fois en PR-AUC (0,2254) et en décrochages trouvés (156 sur 383, 40,7 %).** Au test, aucun candidat ne fait nettement mieux : les 11 premiers sont entre 0,174 et 0,192 et trouvent entre 46 et 53 des 143 décrochages.

- Le bagging, qui a la plus haute PR-AUC au test (0,192), trouve **un** décrochage de plus qu'E069 ; le gradient boosting, deuxième (0,190), **un de moins**.
- Ridge, Lasso et ElasticNet, avec une PR-AUC plus basse que ces deux derniers (0,180 à 0,182), trouvent davantage de décrochages (52 à 53).
- Une PR-AUC plus haute ne donne donc pas forcément plus de décrochages trouvés : elle résume tout le classement, alors que la liste utilisée n'en garde que le haut.

Les modèles plus complexes n'apportent rien de visible sur la liste effectivement utilisée. Le modèle final, linéaire et sans recherche de réglages, ne change pas.

## Robustesse

| Contrôle | Résultat | Preuve |
|---|---|---|
| **Reprise depuis zéro** : toutes les règles finales appliquées à tous les modèles dès le départ (validation seulement) | les 66 expériences communes sont identiques ; même modèle final | [`resultats/10_reprise_depuis_zero/`](resultats/10_reprise_depuis_zero/) |
| **Règle plus stricte** : « le plus haut score gagne » | même modèle | [`rangs_validation_test.csv`](resultats/09_apres_test/tableaux/rangs_validation_test.csv) |
| **15 définitions de la cible** (seuils, référence, poids de la partielle, restructurations…) | E069 bat la taille seule dans les 15, et chaque année (30 sur 30) ; 2,5 à 4,2 fois le hasard | [`variantes_test.csv`](resultats/06_test/tableaux/variantes_test.csv) |
| **Incertitude** : bootstrap par établissement, 50 000 tirages | intervalles des scores et des écarts entre modèles | [`bootstrap_test.csv`](resultats/06_test/tableaux/bootstrap_test.csv) |
| **Sous-groupes** (catégorie, statut, taille, région) | les 16 sous-groupes d'au moins 10 cas sont au-dessus du hasard | [`resultats/07_equite_regions/`](resultats/07_equite_regions/) |
| **Années Covid** (2019-2020, hors entraînement et hors test) | PR-AUC 0,233, contre 0,205 pour la taille seule et 0,090 pour le hasard | [`scores_covid.csv`](resultats/06_test/tableaux/scores_covid.csv) |
| **Calibration** | Brier 0,0468, contre 0,0485 pour le hasard ; lecture par dixième | [`calibration_test.csv`](resultats/06_test/tableaux/calibration_test.csv) |

## Les données

| | |
|---|---|
| **Source** | DREES, *Statistique annuelle des établissements de santé* (SAE), bases statistiques |
| **Période** | 2013 à 2025 |
| **Tables utilisées** | ID, MCO, MCOPED, MCOGER, MCOAVC, URGENCES, SSR (SMR en 2025) |
| **Licence** | Licence Ouverte v2.0 (Etalab) |

> [!NOTE]
> Les données ne sont **pas** dans le dépôt. Leurs adresses et leurs empreintes md5 sont dans [`donnees/sources_donnees_brutes.csv`](donnees/sources_donnees_brutes.csv) : le premier script les télécharge et vérifie chaque archive. Aucune prédiction par établissement n'est publiée.

## Reproduire

```bash
git clone https://github.com/ousmane-soumah01/sae-decrochage-mco.git
cd sae-decrochage-mco
python -m pip install -r requirements.txt
```

L'ACP normée (`scripts/07_acp.Rmd`) demande aussi R, avec les paquets `rmarkdown`, `FactoMineR`, `factoextra`, `ggplot2`, `ggrepel` et `reticulate`.

Depuis la racine du dépôt, dans l'ordre :

```bash
python scripts/00_telecharger.py         # télécharge les 13 archives (~290 Mo) et vérifie leur md5
python scripts/01_extraire.py            # extrait les tables utiles, prouve l'encodage de chaque fichier
python scripts/02_audit_qualite.py       # audit : colonnes, manquants, types, clés, cohérence
python scripts/03_panel.py               # panel : une ligne par établissement et par année
python scripts/04_preanalyse.py          # pré-analyse des règles de la cible et du découpage
python scripts/05_table_modelisation.py  # table de modélisation : une ligne par passage évalué
python scripts/06_dictionnaire.py        # dictionnaire des colonnes du panel
python scripts/07_exploration.py         # exploration des variables, sur l'entraînement seulement
Rscript -e "rmarkdown::render('scripts/07_acp.Rmd', output_dir = 'resultats/03_exploration', output_file = 'acp_normee.html')"
python scripts/08_references.py          # références à battre (hasard, taille seule)
python scripts/09_cases_vides.py         # cases vides : méthodes comparées, règle retenue (~25 min)
python scripts/10_modeles.py --modele tous --niveau 1            # tous les modèles, réglages par défaut
python scripts/10_modeles.py --modele tous --niveau 1 --passe    # avec les variables du passé
python scripts/10_modeles.py --modele <modele> --niveau 2 [--passe]            # recherche de réglages
python scripts/10_modeles.py --modele <modele> --niveau <n> [--passe] --platt  # calibration au bout de la chaîne
python scripts/10_modeles.py --tableau   # table des chaînes, candidats, modèle final, étapes manquantes
python scripts/11_reapprendre.py         # réapprentissage des candidats sur tout l'entraînement
python -m pytest                         # 286 tests unitaires et d'intégration
```

`10_modeles.py --tableau` indique, pour chaque modèle, l'étape qui manque encore à sa chaîne. Chaque script dit, en tête de fichier, ce qu'il lit et ce qu'il produit.

> [!WARNING]
> `scripts/12_test.py` évalue le modèle final sur le test (2023-2024). Il a été lancé **une seule fois**, le 05/12/2026, et refuse désormais de tourner (`resultats/06_test/test_fait.json`). Ses résultats sont dans `resultats/06_test/`, `07_equite_regions/` et `08_interpretation/`.

Après le test, pour information (sans relancer le test) :

```bash
python scripts/13_apres_test.py                              # matrices de confusion, longueur de liste, profils, variantes
python scripts/14_reprise_depuis_zero.py --reprise <dossier> # reprise depuis zéro comparée au projet
python scripts/15_trouves_validation.py                      # décrochages trouvés en validation (~20 min)
```

Les documents, chaque ligne depuis la racine du dépôt (LaTeX est nécessaire pour le rapport et les slides) :

```bash
python -m nbconvert --to notebook --execute --inplace notebooks/rapport_complet.ipynb   # notebook complet
python -m nbconvert --to html --template notebooks/sommaire --no-input --TagRemovePreprocessor.enabled=True --TagRemovePreprocessor.remove_all_outputs_tags=controle notebooks/rapport_complet.ipynb   # sa version HTML
python rapport/figures.py && cd rapport && latexmk -pdf rapport.tex       # rapport
python slides/figures.py && cd slides && latexmk -pdf slides.tex          # slides
```

L'application lit les tableaux de `resultats/` et marche dès le téléchargement du dépôt :

```bash
streamlit run app/app.py
```

## Où trouver quoi

| Dossier | Contenu |
|---|---|
| [`rapport/rapport.pdf`](rapport/rapport.pdf) | le rapport de 6 pages |
| [`slides/slides.pdf`](slides/slides.pdf) | les slides de la soutenance |
| [`notebooks/rapport_complet.ipynb`](notebooks/rapport_complet.ipynb) | le rapport complet, exécutable (aussi en [HTML](notebooks/rapport_complet.html)) |
| [`resultats/01_qualite_donnees/`](resultats/01_qualite_donnees/) | extraction, encodages, audit de qualité |
| [`resultats/02_preanalyse/`](resultats/02_preanalyse/) | règles de la cible et du découpage, chiffres à l'appui |
| [`resultats/03_exploration/`](resultats/03_exploration/) | exploration des variables, ACP normée |
| [`resultats/04_references/`](resultats/04_references/) | hasard et taille seule, pli par pli |
| [`resultats/05_cases_vides/`](resultats/05_cases_vides/) | méthodes de remplissage comparées |
| [`resultats/06_modeles/`](resultats/06_modeles/) | journal des expériences, scores par pli, courbes d'apprentissage, table des chaînes |
| [`resultats/06_test/`](resultats/06_test/) | test : scores, bootstrap, calibration, variantes de la cible, classes, Covid |
| [`resultats/07_equite_regions/`](resultats/07_equite_regions/) | sous-groupes : catégorie, statut, taille, région |
| [`resultats/08_interpretation/`](resultats/08_interpretation/) | coefficients du modèle final |
| [`resultats/09_apres_test/`](resultats/09_apres_test/) | matrices de confusion, longueur de liste, profils des erreurs |
| [`resultats/10_reprise_depuis_zero/`](resultats/10_reprise_depuis_zero/) | reprise depuis zéro, comparée étape par étape |
| [`docs/decisions.md`](docs/decisions.md) | chaque choix de méthode, sa justification et ses chiffres ; définitions en phrases simples |
| [`docs/nettoyage_donnees.md`](docs/nettoyage_donnees.md) | audit et règles de nettoyage |
| [`docs/dictionnaire.md`](docs/dictionnaire.md) | chaque colonne du panel : définition DREES, unité, source, règle |

```text
sae-decrochage-mco/
├── config.yaml     paramètres du projet (années, seuils, règles de la cible et du choix)
├── donnees/        liste des sources ; brutes/, extraites/, preparees/ non versionnés
├── src/            fonctions réutilisables, chacune testée
├── scripts/        étapes numérotées de 00 à 15
├── tests/          unitaires (une fonction à la fois) et intégration (la chaîne de bout en bout)
├── modeles/        modèles réappris ; seul le modèle final E069 est versionné
├── resultats/      tableaux et figures, rangés par étape
├── notebooks/      rapport complet, exécutable, et son export HTML
├── rapport/        rapport de 6 pages (PDF, LaTeX) et ses figures
├── slides/         slides de la soutenance (PDF, LaTeX) et leurs figures
├── app/            application Streamlit : liste à suivre, modèles, robustesse
└── docs/           décisions, nettoyage, dictionnaire
```

## Avancement

- [x] Données : téléchargement, extraction, encodages, audit de qualité
- [x] Panel, règles de la cible avec leur pré-analyse, dictionnaire
- [x] Découpage dans le temps et règles d'évaluation
- [x] Table de modélisation, exploration, cases vides
- [x] Modèles : 77 expériences, choix sur 5 plis de validation, modèle final E069
- [x] Test final, lancé une seule fois, et son bilan
- [x] Analyses après le test et reprise depuis zéro
- [x] Rapport complet (notebook), rapport de 6 pages et slides
- [x] Application Streamlit

## Licence et source

Code sous licence [MIT](LICENSE). Données : DREES, *Statistique annuelle des établissements de santé*, Licence Ouverte v2.0 (Etalab).
