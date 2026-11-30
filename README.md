# Prompteur du studio

Un prompteur qui **suit la voix** et **enregistre la voix off phrase par phrase**, pour enregistrer soi‑même sans logiciel de montage. Tout tourne en local : la reconnaissance vocale (Vosk, modèle français léger) ne sort pas du PC.

## Lancer
```
powershell -ExecutionPolicy Bypass -File lancer_prompteur.ps1 [-Lecture chemin\lecture.md] [-Racine dossier\des\prises]
```
Le script prépare le texte (`prepare.py` lit un texte de lecture, `script/lecture_*.md`), démarre `serveur.py` sur **127.0.0.1:8778** dans une fenêtre réduite (la fermer arrête le serveur) et ouvre Chrome.
Première installation : `python -I installer.py` télécharge la bibliothèque Vosk (5,8 Mo) et le modèle français (42 Mo), qui ne sont pas dans le dépôt.

## Utiliser
1. Choisir son micro dans la liste, puis **Espace** pour suivre la voix.
2. Lire normalement : chaque ligne validée devient une prise, coupée sur les horaires des mots, en WAV mono 24 bits.
3. Dans la marge : ▶ (ou **P**) réécouter, ⟲ (ou **R**) refaire la ligne, **⌫** refaire la ligne précédente, ★ (ou **C**) choisir la prise, ✎ (ou **E**) réécrire la ligne, ◉ (ou **L**) prise libre, sans vérifier les mots.
4. Fin de bloc : **A** assemble les prises choisies en un fichier par bloc.
5. **↓ ↑** une ligne affichée, **Maj+↓ ↑** une phrase, **PgDn PgUp** un bloc, **M** miroir, **+ −** taille.
6. **La molette** fait défiler la vue sans déplacer la position de lecture (la ligne de lecture pâlit). Un clic sur un mot repart de là ; sinon la vue revient sur la position dès qu'elle bouge (voix, flèches).

Au rechargement, la page reprend à la première ligne pas encore enregistrée.

## Fichiers produits (dans la racine des prises)
- `<bloc>/<bloc>_lNN_pK.wav` : une prise par ligne (NN = numéro de ligne dans le bloc), K jamais réutilisé.
- `<bloc>_moi.wav` : le bloc assemblé.
- `index.json` : les prises, la prise choisie, le texte lu, la transcription Vosk, la méthode de coupe, les prises libres.
- `modifications.json` : les lignes réécrites (origine, nouveau texte, historique). Elles sont à reporter dans le texte de référence après vérification des faits.

## Sécurité
Le serveur n'écoute que sur 127.0.0.1, valide les noms de bloc et de ligne, refuse les hôtes et origines étrangers, ne liste aucun dossier, plafonne un envoi à 20 Mo et n'écrit que dans sa racine.

## Règles apprises
- Le modèle Vosk se charge depuis une **adresse absolue** (il tourne dans un worker), et l'archive tar.gz doit contenir **ses entrées de dossiers**.
- Pour suivre un texte : ne traiter que les mots nouveaux de chaque résultat partiel ; les nombres et les petits mots sont « faibles » ; un saut lointain n'est accepté que si le mot suivant le confirme ; un jeton sans mot (ponctuation, ‖, notes) n'est jamais la position.
- Les horaires de mots de Vosk tombent pile sur les échantillons du micro si Vosk reçoit exactement les mêmes échantillons que l'enregistreur.
- Le seuil de parole se mesure sur les 20 dernières secondes, pas sur la fenêtre de la coupe.
- Tester sans micro : Chrome sans fenêtre avec `--use-fake-device-for-media-stream --use-file-for-fake-audio-capture=<prise.wav>`, piloté par le protocole DevTools.
- Le micro s'ouvre sans annulation d'écho, réduction de bruit ni gain automatique ; `?filtres=1` dans l'adresse les remet.
