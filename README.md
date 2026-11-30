# Météo Alertes Belgique

La recherche propose des localités belges dès la saisie d’un nom ou d’un code postal. Frasnes-lez-Gosselies s’affiche au démarrage. Les échéances sont en heure belge.

- Le bandeau affiche les derniers relevés de la station de Rèves pour Rèves, Frasnes-lez-Gosselies et Les Bons Villers. Le ressenti provient de la station, ou est calculé avec son vent et son humidité. Si le vent de Rèves manque, un relevé récent et proche dans le temps du vent à Charleroi (EBCI) peut être utilisé avec la température et l’humidité de Rèves. En dernier recours, le ressenti des modèles est identifié comme une estimation locale. Pour les autres localités, ou si Rèves est indisponible, le bandeau choisit la station la plus proche parmi les réseaux meteo-be.net et METAR avec une mesure de moins de 45 minutes dans un rayon de 15 km. Sans mesure à proximité, il affiche une estimation pour l’heure en cours. L’icône et le descriptif s’appuient sur AROME HD et ICON-D2 ou sur une observation METAR exploitable datant de 75 minutes au plus et située à 15 km au plus. Une observation est identifiée par sa station et son heure.
- Jour, Résumé 7j et Graphiques combinent automatiquement AROME France HD, ICON-D2, ECMWF IFS HRES (9 km), ECMWF IFS Open Data (0,25°) et ICON-EU. Les moyennes utilisent les valeurs disponibles pour chaque variable et chaque heure. Dans Résumé 7j, les deux icônes couvrent 6 h–12 h et 12 h–22 h, en heure belge. Elles tiennent compte des précipitations horaires et des codes météo avant de présenter le ciel ou le brouillard. Jour privilégie le ciel observé pour la période en cours. Pour les périodes à venir, l’icône de brouillard demande un signal de durée représentative, appuyé par les codes météo ou par une faible visibilité sans précipitations. Les quatre cartes avancent aux changements de période (6 h, 12 h, 18 h et minuit). Le minimum à l’aube, le maximum de l’après-midi, la valeur à 18 h et le minimum nocturne sont arrondis au degré près avec le ressenti correspondant. Le minimum autour du lever du soleil retient la valeur la plus basse parmi les modèles disponibles, avec le ressenti du même modèle à la même heure. Il est mémorisé par localité et par date après la fin du créneau de l’aube, dans la mémoire de l’application. Les durées et cumuls quotidiens exigent une série horaire complète.
- La vigilance locale utilise AROME France HD, ICON-D2, ICON-EU et ECMWF IFS selon disponibilité. La carte de températures dans En direct s’affiche en entier à 100 %. Elle peut être agrandie jusqu’à 300 % et parcourue en hauteur et en largeur.
- Le signal de fortes pluies se déclenche dès 20 mm en 1 h ou 6 h, ou 25 mm en 24 h. Les cumuls n’utilisent que les heures consécutives disposant de données. Ces seuils locaux sont inspirés des [critères de pluie de l’IRM](https://www.meteo.be/fr/meteo/avertissements/legende-pluie).
- Le radar affiche la page de l’IRM et permet de l’ouvrir directement.
- Le bulletin et la vigilance locale analysent les signaux détectés à la localité choisie sur 24 ou 48 heures. Le bulletin est consultable dans Avertissements et téléchargeable en TXT. Les avertissements officiels figurent dans l’onglet Alertes IRM.

## Streamlit Community Cloud

Décompresser le ZIP et déposer les fichiers à la racine du dépôt GitHub de Météo Alertes Belgique. Le fichier d’entrée est `app.py`. Copier tous les fichiers du ZIP, dont `.streamlit/config.toml` pour le thème et le dossier `icons`. Les fonctionnalités de cette version utilisent les sources publiques et ne nécessitent pas de configuration de secret.

## Lancer en local

```sh
python -m pip install -r requirements.txt
python -m streamlit run app.py
```
