"""Accueil : la question, la cible et les chiffres clés du test."""

import streamlit as st

from commun import lire, nombre, pourcent, scores_test

st.title("Prévoir le décrochage d'activité des établissements de santé")
st.markdown("Peut-on repérer, **un an à l'avance**, les établissements dont l'activité de médecine, chirurgie et "
            "obstétrique (MCO) va baisser nettement plus vite que celle de la France ?")

s = scores_test()["pr_auc"]
m = lire("09_apres_test/tableaux/matrices_de_confusion.csv").query("annees == '2023-2024'").set_index("id")
final, taille = m.loc["E069"], m.loc["E002"]
cas = int(final["trouve"] + final["rate"])

st.subheader("Au test (2023-2024)")
a, b, c = st.columns(3)
a.metric("PR-AUC du modèle final", nombre(s["E069"], 3), border=True)
a.caption(f"Taille seule : {nombre(s['E002'], 3)}. Hasard : {nombre(s['E001'], 3)}.")
b.metric("Décrochages trouvés", f"{nombre(final['trouve'])} sur {cas}", border=True)
b.caption(f"Avec une liste de 10 % des établissements chaque année. Taille seule : {nombre(taille['trouve'])}.")
c.metric("Décrochages parmi les signalés", pourcent(final["trouve"] / final["signales"]), border=True)
c.caption(f"Dans l'ensemble des établissements : {pourcent(cas / final[['trouve', 'rate', 'fausse_alerte', 'stable_reconnu']].sum())}.")

st.info("L'avance sur le hasard est nette. L'avance sur la taille seule (+0,024) reste à confirmer : son intervalle "
        "à 95 % va de −0,011 à 0,069 et contient 0.")

gauche, droite = st.columns(2)
gauche.subheader("Ce qu'on appelle décrocher")
gauche.markdown("- Évoluer **plus de 15 points en dessous de la France** d'une année à l'autre, ou arrêter toute "
                "activité MCO.\n- Exemple : de 2023 à 2024, la France fait +1,42 %. Un établissement décroche en "
                "dessous de −13,58 %.")
droite.subheader("À quoi sert le modèle")
droite.markdown("- Il classe les établissements pour **choisir les dossiers à examiner en premier**.\n"
                "- Il ne pose pas de diagnostic et ne donne pas de cause.")
st.caption("L'application lit les tableaux enregistrés du projet. Aucun établissement n'est nommé.")
