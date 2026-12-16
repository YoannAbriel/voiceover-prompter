# Voiceover Prompter (documentation complète, en français)

*English quick start: [README.md](README.md).*

Un prompteur qui **suit la voix** et **enregistre la voix off phrase par phrase**, pour enregistrer soi‑même sans logiciel de montage. Tout tourne en local : la reconnaissance vocale (Vosk, modèle français léger) ne sort pas du PC.

## Lancer
```
powershell -ExecutionPolicy Bypass -File lancer_prompteur.ps1 [-Lecture chemin\lecture.md] [-Racine dossier\des\prises]
```
Le script démarre `serveur.py` sur **127.0.0.1:8778** dans une fenêtre réduite (la fermer arrête le serveur) et ouvre Chrome. Le serveur lit lui-même le texte de lecture (`script/lecture_*.md`, avec `prepare.py`).
- Sans option : le dernier texte choisi dans la page (liste « Texte »), sinon les actes 0 et 1.
- `-Lecture` : ce texte, avec son dossier de prises (et il devient le texte retenu) ; `-Racine` impose un autre dossier de prises. `-Racine` seule : les actes 0 et 1, dans ce dossier (comme avant).
- Si un serveur tourne déjà, `-Lecture` et `-Racine` sont ignorés : choisir le texte dans la page.

### Séance limitée à un film

Le fichier facultatif `seance.json` à côté de `prompteur.html` reste local et hors git. Copier le profil du film à cet emplacement, puis ouvrir le lanceur sans argument. Exemple de profil en UTF-8 pour deux textes déjà présents dans le studio.

```json
{
  "titre": "Mon film",
  "lecture": "videos/mon-film/script/lecture_corps.md",
  "reprises": [
    {"titre": "Ouvertures", "lecture": "videos/mon-film/script/lecture_ouvertures.md"}
  ]
}
```

À chaque ouverture de la page standard, « À enregistrer » reprend la première ligne sans prise sur ce poste. Les lignes déjà enregistrées et les blocs complets disparaissent à la prochaine ouverture. Les numéros de ligne du fichier initial restent en vigueur, pauses comprises. « Reprises du film » réaffiche le corps entier avec ses prises et les éventuels contrôles à revoir. Les autres textes du profil ont chacun une entrée séparée. Le menu ⋯ permet de changer de bloc.

Pour ne montrer que le travail restant sur un seul texte, ajouter `"unique": true` au profil. La barre affiche alors le sélecteur de blocs en haut à gauche, sans menu de textes. La liste `reprises` et les anciens liens `?reprise=…` sont ignorés. Choisir un bloc place le curseur sur sa première phrase restante.

À chaque ouverture de cette séance, la page attend la fin du contrôle en cours et reprend dans l’ordre du texte. Elle garde les phrases sans prise et celles dont la prise retenue (étoile, sinon la dernière) est à refaire ou à écouter. Une alerte acceptée disparaît, sauf si la prise porte encore ta marque X. Le compteur distingue les trois cas. Les lignes restent en place pendant la lecture pour permettre une reprise immédiate. Le filtrage se refait à la prochaine ouverture. Quand tout est traité, la page indique « Rien à revoir ». Aucune prise n’est effacée.

Le serveur partage un seul texte entre les onglets. Garder une seule fenêtre de prise. Arrêter l’écoute et attendre les coches avant de changer de texte ou de recharger. Le profil filtre la page, sans restreindre l’API du studio. Pour retrouver le catalogue complet, ouvrir `/prompteur.html?libre=1` ou retirer le profil local. Les arguments explicites du lanceur PowerShell ouvrent aussi le catalogue complet.

### Séance avec sélecteur de sections

Dans le profil local, ajouter une liste `sections` de vues `{"titre":"…","lecture":"videos/…/script/lecture_….md"}`. Donner aussi la première lecture à la racine pour le lanceur. Ce mode remplace les vues par défaut. Chaque section garde le texte entier et son dossier de prises. Elle reprend à la première phrase vierge, même quand une prise précédente est signalée. Les titres de niveau 2 forment le sélecteur de chapitres. Les blocs restent accessibles séparément.

Une vue peut recevoir `"reperes":{"ab-01":[{"ligne":1,"mot":1,"src":"reperes_film/image.svg","legende":"Repère provisoire"}]}`. Placer les fichiers locaux sous le dossier de la page. Ordonner les repères par ligne d’origine puis par mot suivi, tous deux à partir de 1. La légende ne participe pas à la reconnaissance. Le bouton Images mémorise le masquage. Avec `"formatImages":"plans"` à la racine du profil, un clic sur le plan alterne 2 tailles sur écran large sans changer de mot. Le dictionnaire facultatif `diction` à la racine accepte les mêmes entrées que DITS pour les noms absents du modèle. Garder toutes les données du film hors de ce dépôt.

### Aide au jeu et à la vitesse

À l’arrêt, faire un **clic droit sur un mot**. Choisir de le détacher, de laisser retomber la voix ou de le dire sans accent particulier. Pour tenir un son, répéter la lettre dans le champ, par exemple « trèès ». Vider le champ rend au mot son orthographe habituelle. Le conseil de prononciation et l’allure concernent toute la ligne. **Garder** mémorise les changements dans ce navigateur. **Rétablir la ligne** enlève les réglages personnels de la réplique. Les corrections de texte ont leurs propres réglages.

Le bouton **Jeu** montre ou masque les ajouts. Le vert indique un appui léger, la flèche descendante violette une voix qui se pose. Après une virgule, la flèche horizontale rappelle d’enchaîner. L’orange suit la parole. Le clic gauche sur le mot reste disponible. Les lettres supplémentaires et les conseils ne changent ni la reconnaissance, ni le texte envoyé avec la prise.

La marge indique l’allure de chaque réplique et sa durée de parole approximative, hors pauses. Cliquer sur la durée pour changer l’allure. La voix pilote toujours le défilement. Les durées du profil sont librement choisies. Pour adapter la durée en cas de changement manuel, le calcul utilise 150, 185 et 225 mots par minute pour « Posé », « Conversation » et « Vif », avec un arrondi à la demi-seconde.

Exemple de champs facultatifs dans une entrée de `sections` pour le bloc « ab-01 » dont la première ligne est « C’est très loin, » et la seconde « mais on y est. ».

```json
{
  "jeu": {
    "ab-01": [
      {"ligne": 1, "mot": "très", "jeu": "appui", "tenue": "trèès"},
      {"ligne": 2, "mot": "est", "jeu": "poser", "conseil": "Laisse venir le soulagement."}
    ]
  },
  "allure": {
    "ab-01": [["naturel", 1.5], ["pose", 2]]
  }
}
```

Les lignes et les occurrences d’un mot sont comptées à partir de 1. Écrire le mot visible avec sa casse et ses apostrophes, sans ponctuation extérieure. Pour le viser à sa deuxième apparition, ajouter `"occurrence": 2`. Chaque paire dans `allure` donne le rythme et les secondes de la ligne correspondante, dans l’ordre du texte d’origine.

### Un dossier de prises par texte
| Texte de lecture (`videos/<vidéo>/script/`) | Dossier des prises (`videos/<vidéo>/`) |
|---|---|
| `lecture_actes0-1.md` | `son/voix/moi/` |
| `lecture_test_micro.md` | `son/voix/test_micro/` |
| tout autre `lecture_<nom>.md` | `son/voix/<nom>/` |

La correspondance se règle dans `textes.json` (clé : le nom du fichier, ou son chemin depuis le studio pour viser un seul texte ; valeur : un chemin relatif au dossier de la vidéo, ou absolu). Relancer le serveur après l'avoir modifiée. Le texte choisi est retenu dans `dernier_texte.json` (local).

**Textes archivés.** Les textes déjà enregistrés ou de test vont dans la liste « archives » de `textes.json` : ils disparaissent du menu du prompteur (la case « montrer ce qui est déjà fait », dans le menu ⋯, les réaffiche, marqués ✓), mais restent ouvrables, et leurs prises ne bougent pas. Une longue séance se découpe en plusieurs textes de lecture (par exemple `lecture_acte3a.md`, `lecture_acte3b.md`), un par partie, pour enregistrer petit à petit : chacun a son dossier de prises.
Première installation : `python -I installer.py` télécharge la bibliothèque Vosk (5,8 Mo) et le modèle français (42 Mo), qui ne sont pas dans le dépôt.

**Après une mise à jour du prompteur, fermer la fenêtre du serveur avant de relancer** : le script réutilise un serveur qui tourne déjà, et l'ancien serveur ne connaît pas les nouvelles adresses (`/lexique`, `manuel`, `/textes`, `/texte.js`). Recharger la page ne suffit pas.

Le serveur fait contrôler chaque nouvelle prise, en arrière-plan, par `pipeline/son/controle_voix.py`. Ce script a besoin de numpy : le serveur prend le Python de la variable d'environnement `PROMPTEUR_PYTHON_NUMPY`, sinon celui de Blender 5.3. Sans lui, le prompteur marche comme avant, sans nouveaux drapeaux, et la fenêtre du serveur le dit.

## Utiliser
L'interface garde l'essentiel en haut : texte, bloc, micro, 2e micro, **Suivre ma voix**, **Revue**, et l'état (prêt, son perdu, lignes signalées ; l'infobulle donne la prochaine prise). Le reste est dans **⋯** : défilement à la voix, assembler le bloc, écouter le bloc assemblé, revue de tout le bloc, blancs, miroir, taille. **?** (ou **H**) montre les raccourcis, masqués par défaut (le choix est retenu). Dans la marge, ✓ et ⚑ restent ; ▶ ⟲ ◉ ✎ ★ apparaissent au survol de la ligne et sur la ligne courante. Tous les raccourcis clavier restent.

0. **Texte** (liste en haut à gauche) : le texte à lire. En changer ouvre son dossier de prises (index, qualité, réécritures, analyse), puis la page se recharge. C'est refusé pendant l'écoute ou l'envoi d'une prise ; si une prise est en cours d'analyse, le serveur attend qu'elle finisse (20 s au plus).
   - **Le micro** : son nom est affiché dans la barre (en vert quand il est ouvert) et **noté avec chaque prise** (`micro` dans `index.json`, et en petit dans la liste des prises ★, et à la réécoute), pour comparer deux micros à coup sûr.
   - **Un bloc dont le titre nomme un micro** (« tm-01 · Micro A50 », « tm-02 · Micro DJI ») : la barre passe au rouge si ce n'est pas lui. En arrivant sur le bloc, la page le choisit dans la liste s'il y est ; pendant l'écoute, elle met l'écoute en pause. Espace avec un autre micro demande une seconde pression.
   - **Deux micros** (« 2e micro » dans la barre, retenu comme le premier) : le second est enregistré en même temps, sans reconnaissance. Chaque prise a son double `<bloc>_lNN_pK_m2.wav`, coupé au même passage : la page le retrouve par les horodatages des trames, puis l'aligne par corrélation croisée (±300 ms) sur le principal. `index.json` note `micro2`, `decalage_ms` (écart mesuré entre les deux micros), `correlation` et `perte2_ms`. « ▶ 2e » dans la liste des prises (★) le fait écouter. Le principal pilote tout (suivi, coupe, contrôle, assemblage, nettoyage) ; les `_m2` ne sont ni contrôlés ni assemblés.
   - Test de micro : avec le A50 en principal et le DJI en « 2e micro », **une seule lecture de tm-01 suffit** ; la garde du bloc accepte le second micro, et la page le conseille quand les deux sont branchés.
   - **« son perdu : 0 ms »** dans la barre (pour les deux micros en mode double) : le son que la capture n'a pas reçu (trous dans les horodatages de la piste). Une prise qui en contient le dit, et `index.json` le note (`perte_ms`) : à refaire.
1. Choisir son micro dans la liste, puis **Espace** pour suivre la voix.
2. Lire normalement : chaque ligne validée devient une prise, coupée sur les horaires des mots, en WAV mono 24 bits.
   - La reconnaissance n'écoute que les mots du texte (grammaire de Vosk, voir « Règles apprises ») ; `?grammaire=0` dans l'adresse la rend libre, pour comparer.
   - Si tu enchaînes sur la ligne suivante avant que la ligne soit validée, la coupe tombe quand même dans le blanc entre les deux phrases.
3. Dans la marge : ▶ (ou **P**) réécouter, **O** l'original d'une ligne d'élan (voir plus bas), ⟲ (ou **R**) refaire la ligne, **⌫** refaire la ligne précédente, ★ (ou **C**) choisir la prise, ✎ (ou **E**) réécrire la ligne, ◉ (ou **L**) prise libre, sans vérifier les mots.
4. Fin de bloc : **A** assemble les prises choisies en un fichier par bloc.
5. **↓ ↑** une ligne affichée, **Maj+↓ ↑** une phrase, **PgDn PgUp** un bloc, **Maj+PgDn** l'acte suivant, **Maj+PgUp** le début de l'acte (puis l'acte précédent), **M** miroir, **+ −** taille.
   - La liste des blocs les groupe par acte (les titres « ## … » du texte de lecture : « Acte 1 : Le mur », « Test micro »), et le texte affiche le titre de chaque acte.
6. **La molette** fait défiler la vue sans déplacer la position de lecture (la ligne de lecture pâlit). Un clic sur un mot repart de là ; sinon la vue revient sur la position dès qu'elle bouge (voix, flèches).
7. **⚑ dans la marge** : le contrôle automatique signale la prise qui sert (la choisie, sinon la dernière). Rouge : à refaire (bord coupé, saturation, morceau de la ligne voisine, début ou fin manquants). Orange : à écouter.
   - Le survol donne les raisons. Un clic les affiche sous la ligne, avec ▶ écouter, ⟲ refaire et « ignorer ». Une prise ignorée le reste quand on recalcule. Pour la rétablir : « ⚑ ignoré » dans la liste des prises (★, sur une ligne qui en a plusieurs).
   - **F** va à la prochaine ligne signalée, **Maj+F** à la précédente, sur son premier mot.
   - Après une prise, « analyse… » s'affiche quelques secondes à la place du drapeau.
   - La barre du haut compte les lignes signalées du bloc, puis de tout le texte (rouge / orange).
   - **X** signale toi-même la prise qui sert (celle que tu viens de réécouter, sinon celle de la ligne) : drapeau rouge, « signalée par toi à l'écoute », même si le contrôle la trouve bonne ou qu'elle est ignorée. **X** de nouveau retire la marque ; le panneau du drapeau a aussi un bouton. Elle compte dans « à refaire », dans F et Maj+F. Une nouvelle prise de la ligne repart sans marque.
8. **Revue rapide (V, ou le bouton « Revue »)** : la page réécoute à la suite les prises signalées (à refaire, à écouter ; sans les ignorées ni celles déjà marquées X), avec 0,5 s de blanc entre deux. Elle se place sur chaque ligne et donne ses raisons dans « État ».
   - Pendant une prise ou le blanc qui la suit : **Entrée** bonne (la prise est « ignorée »), **X** à refaire (marque à la main), **→** passer, **←** réécouter la précédente, **Espace** pause, **Échap** (ou V) quitter. Sans touche, la suivante vient d'elle-même.
   - **Maj+V** (ou « tout le bloc » coché) : toutes les prises du bloc courant, « ok » comprises, pour une écoute continue.
   - À la fin, un résumé (« 12 bonnes, 5 à refaire, 3 passées ») ; F mène ensuite aux lignes signalées.

Au rechargement, la page reprend à la première ligne pas encore enregistrée.

## Ce que montre la page (06/12/2026)
Retour de l'utilisateur pendant la séance v4 : perdu entre les phrases qui reviennent et les variantes, consignes trop denses, « pas assez visuel ». La page montre maintenant, de loin :
- **La tête de chaque bloc** : l'identifiant, puis **l'intention en une ligne courte et grande** (la première phrase de « Intention »), des pastilles (débit visé « ≈ 150 », nombre de lignes neuves et d'élan). Le reste de l'intention et le **Repère** (qui sert au montage) se replient sous « ▸ consigne complète · repère ».
- **Les lignes d'élan** (*(élan)* dans le texte de lecture : déjà dans la vidéo, relues pour le ton) : plus petites, grises, en retrait derrière un pointillé, sous un badge « déjà dans la vidéo · pour le ton ». La **ligne neuve** d'un bloc qui a des lignes d'élan porte une **barre ambre** à gauche : c'est elle qu'on garde. Le suivi de la voix et l'enregistrement marchent pareil sur les deux (les lire ou les enregistrer, au choix).
- **▶ original** (ou **O** sur la ligne courante) : écoute la prise montée d'origine d'une ligne d'élan, sans rien enregistrer. À côté : la date de l'original et, s'il le faut, une précision (« coupée dans une ligne plus longue », « texte un peu différent », « phrase réécrite depuis : le ton seulement », « prise d'aujourd'hui »). Le survol donne la prise exacte et le texte de l'original. Pendant le suivi, le passage écouté est exclu des prises, comme une réécoute ▶.
- **Les variantes** : un bandeau jaune « VARIANTE de f2-01 » (et dans la liste des blocs « ↳ variante de f2-01 ») ; le bloc principal dit « version principale · variante plus bas ». Dans la variante, **les mots qui changent sont surlignés** ; au-dessus de la ligne, « f2-01 l01 disait : … » avec les mots retirés barrés en rouge, ou « = f2-02 l02, sans changement ». Le mot à mot est calculé par la page (plus longue sous-suite commune des mots), et refait après une réécriture ✎.
- **Les signes de lecture** : **gras** = mot en gras souligné d'un trait ambre épais (appuyer) ; ‖ = un **trait vertical rouge** (blanc net) ; / = petite barre bleue (souffle possible) ; *(2 s)* = une **jauge**, une case bleue par seconde (demi-case pour ,5) et la durée ; « ? », « ! », « : », « » » ne passent jamais seuls à la ligne.
- **La ligne courante** a une bande claire derrière elle, en plus du mot souligné.

## Fichiers produits (dans la racine des prises)
- `<bloc>/<bloc>_lNN_pK.wav` : une prise par ligne (NN = numéro de ligne dans le bloc), K jamais réutilisé.
- `<bloc>_moi.wav` : le bloc assemblé.
- `index.json` : les prises, la prise choisie, le texte lu, la transcription Vosk, la méthode de coupe, le micro, le son perdu (`perte_ms`), les prises libres. Les prises sont toujours en 48 kHz, 24 bits, mono.
- `modifications.json` : les lignes réécrites (origine, nouveau texte, historique). Elles sont à reporter dans le texte de référence après vérification des faits.
- `qualite.json` : le contrôle de chaque prise (« refaire », « ecouter » ou « ok », raisons, mesures, « ignorée », « manuel »), écrit par `controle_voix.py`, par « ignorer » et par X (`manuel: true` : signalée à la main).

## Sécurité
Le serveur n'écoute que sur 127.0.0.1, valide les noms de bloc et de ligne, refuse les hôtes et origines étrangers, ne liste aucun dossier, plafonne un envoi à 20 Mo et n'écrit que dans sa racine.

## Règles apprises
- Le modèle Vosk se charge depuis une **adresse absolue** (il tourne dans un worker), et l'archive tar.gz doit contenir **ses entrées de dossiers**.
- Pour suivre un texte : ne traiter que les mots nouveaux de chaque résultat partiel ; les nombres et les petits mots sont « faibles » ; un saut lointain n'est accepté que si le mot suivant le confirme ; un jeton sans mot (ponctuation, ‖, notes) n'est jamais la position.
- Les horaires de mots de Vosk tombent pile sur les échantillons du micro si Vosk reçoit exactement les mêmes échantillons que l'enregistreur.
- Le seuil de parole se mesure sur les 20 dernières secondes, pas sur la fenêtre de la coupe.
- Tester sans micro : Chrome sans fenêtre avec `--use-fake-device-for-media-stream --use-file-for-fake-audio-capture=<fichier.wav>`, piloté par le protocole DevTools.
  - **Le faux micro ne lit que du WAV 16 bits.** Une prise du prompteur (24 bits) donne un silence total : il faut d'abord la convertir.
- Sous Windows, `os.replace` échoue si un autre programme lit le fichier visé à cet instant.
  - Le serveur réessaie donc l'écriture de `index.json`, que l'analyse lit pendant qu'on enregistre.
  - Il n'ouvre jamais `qualite.json` pendant une analyse. Un « ignorer » reçu à ce moment attend en mémoire, puis s'écrit sur une relecture du fichier.
- Le caractère ⚑ s'affiche en émoji rouge sous Windows, quelle que soit la couleur demandée. Suivi du sélecteur U+FE0E (`⚑︎`), il redevient un caractère qui prend la couleur du style.
- Le micro s'ouvre sans annulation d'écho, réduction de bruit ni gain automatique ; `?filtres=1` dans l'adresse les remet.
- **Grammaire de Vosk (30/11/2026)** : le petit modèle français accepte, à la création du module de reconnaissance, une liste de phrases (JSON) à la place de son modèle de langue ; il en tire les paires de mots probables. Dans vosk-browser 0.0.8 : `new model.KaldiRecognizer(48000, JSON.stringify([...phrases, "[unk]"]))`.
  - On donne chaque ligne du texte et chaque bloc d'un seul tenant (pour enchaîner les lignes), nombres en lettres (« 30 000 » → trente mille, « 1,3 » → un virgule trois, « % » → pour cent), plus `[unk]` pour ce qui n'est pas dans le texte.
  - **Un mot absent du lexique du modèle est ignoré sans erreur.** Le lexique est la table des mots de `graph/Gr.fst` dans l'archive du modèle (135 769 mots) : le serveur la sert sur `GET /lexique`, et la page écrit chaque mot dans l'orthographe du modèle (« l'ia », « est-ce », « vingt-sept » y sont ; « s'automatise », « gardez-les » sont coupés).
  - Les mots inconnus du modèle passent par leur forme dite, dans `DITS` en tête du script : METR → maître, GPT → j'ai pété, OpenAI → open aille, Anthropic → anthropique, superintelligence → super-intelligence, Kokotajlo → coco taille lo, 3D → trois dé. **À compléter pour un nouveau texte** : regarder `PROMPTEUR_DEBUG.horsLexique()` dans la console, et les transcriptions de `index.json`.
  - Mesuré sur les 188 vraies prises du 30/11 : mots du texte retrouvés tels quels 88 % sans grammaire, 96 % avec ; lignes reconnues jusqu'à leur dernier mot 89 % avec l'ancienne page, 96 % maintenant ; « IA » 10 sur 21, puis 19 ; « AI » 1 sur 5, puis 5. Les variantes dans la grammaire (« y a » pour IA…) n'aident pas : seule la première forme y va.
  - La grammaire ne fait pas mieux sur une fin de prise coupée trop court : c'est la coupe qu'il faut juste.
  - Une ligne réécrite pendant l'écoute recrée le module avec la nouvelle grammaire ; ses horaires sont décalés du nombre d'échantillons déjà reçus.
- **Suivi : un mot entendu peut valoir un mot du texte de plusieurs façons** (`correspond`) : le mot lui-même, une fin qui se prononce pareil (suit/suis, demi/demie, mesurer/mesure), un mot coupé en deux ou trois par le modèle (« super intelligence », « deep mind », « data centers »), une forme de `DITS` (« y a » ou « il y a » pour IA), une abréviation (« cm »), une élision collée (« dia » pour « d'IA »).
  - Le préfixe de 5 lettres ne suffit plus si le mot entendu fait moins de la moitié du mot du texte : « super » validait « superintelligence », et la ligne se coupait au milieu du mot (a1-17 l6/l7).
- **Validation par le silence : jamais sur une pause écrite au milieu de la ligne** (retour de l'utilisateur, 30/11 : « il passe direct à la suite, et ça coupe »).
  - Chaque ligne est découpée en morceaux : un `‖` ou une fin de phrase (. ? ! : ; …) ouvre le suivant.
  - Le silence de 0,6 s ne valide la ligne que si 70 % de ses mots **et la moitié des mots de son dernier morceau** ont été entendus. Sans ce dernier morceau, il faut 2,5 s de silence.
  - Avant ce réglage, sur le pilote v4, « Qui a pu imaginer un truc pareil ? ‖ Un romancier ? ‖ Un général ? ‖ Non. » était coupé après « pareil », et une prise de « … le même mot : « continuer ». » perdait « continuer ». 16 lignes sur 140 de la v4 ont une pause interne.
- **Après une reprise (⟲, ◉), on reste à côté de la ligne refaite** : le curseur va sur la ligne suivante du texte, pas sur la prochaine ligne pas faite. ⌫ refait encore la même ligne ; **N** va à la prochaine ligne pas encore faite.
- **Coupe quand la suite a déjà été lue** (ligne validée par un mot de la ligne suivante, ou au silence après elle) : d'après les horaires de Vosk, A = fin du dernier mot de la ligne, B = premier mot entendu après A qui reprend le début des lignes suivantes (confirmé par le mot d'après). La coupe tombe dans le plus long blanc entre A et B ; les mots entendus entre les deux et rattachés à rien (« lire » pour « l'IA ») restent du côté de ce blanc. Jamais au-delà du début du premier mot suivant.
  - Sans horaires, la fin estimée vient du dernier mot reconnu de la ligne, et la coupe va dans le plus long blanc avant le premier mot reconnu de la suivante.
  - Le début ne tombe jamais après le début du premier mot selon Vosk : un premier mot dit doucement passe sous le seuil d'énergie.
  - Test au faux micro sur les vraies prises (dix scénarios, dont quatre où la pause entre deux phrases est ramenée à 0,15 s) : 22 prises justes sur 26 avec l'ancienne page (elle met « pas grave » dans la prise de a1-13 l5, deux fois), 26 sur 26 avec la nouvelle, avec ou sans grammaire. Les défauts a1-17 l6/l7 et a1-09 l2 dépendaient du moment où arrivent les résultats de Vosk : le rejeu ne les reproduit pas, mais leurs causes sont corrigées (préfixe « super », coupe sans frontière).
- Le faux micro de Chrome rejoue le fichier en boucle ; `%noloop` après son chemin (`--use-file-for-fake-audio-capture=fichier.wav%noloop`) le joue une fois.
- **Signalement à la main** : `POST /qualite?…&manuel=1|0`, mêmes règles que « ignorer » (rien n'est écrit pendant une analyse). Une prise pas encore contrôlée mais en file d'analyse garde sa marque en mémoire, et elle est écrite à la fin de son analyse ; sans contrôle possible (pas de numpy), le serveur refuse (404). `controle_voix.py` doit garder `manuel` quand il recalcule, comme `ignoree`.
- Une transcription peut contenir `[unk]` : la grammaire a entendu quelque chose qui n'est pas dans le texte (un mot ajouté).
- **Originaux des lignes d'élan (06/12/2026, `originaux.py`)** : le serveur cherche, à chaque chargement de la page (`/texte.js`), la prise qui sert (choisie, sinon la dernière) de chaque ligne d'élan dans les `index.json` des dossiers de prises de la vidéo (`son/voix/*/`). Il prend la version nettoyée (`<dossier>_propre/<bloc>/<bloc>_lNN.wav`) si elle existe et n'est pas plus vieille que la prise, sinon la prise brute ; il la sert en `GET /original?id=N` (lecture seule, liste fermée de fichiers).
  - Correspondance sur les mots (sans ponctuation, notes ni ‖) : exacte ; suite de deux ou trois lignes d'un bloc (enchaînées) ; morceau d'une ligne plus longue, **coupé sur les horaires de mots de Whisper** (`whisper.json` du dossier, prise brute, ±0,3 s, fondus de 15 ms) ; un mot que Whisper écrit autrement au bord du morceau (« 20. » pour « vingt ») est compté quand même. Vérifié le 06/12 : les 6 morceaux coupés des textes v4, retranscrits par Whisper, disent exactement la phrase d'élan ; proche (78 % des mots) ; approchée (55 % : phrase réécrite, le ton seulement).
  - Une relecture d'élan enregistrée n'est jamais un original. Les dossiers de la séance en cours (le texte ouvert et ses frères pas archivés : `lecture_v4_fin.md` → `lecture_v4_*.md`) ne servent qu'à défaut : une ligne neuve d'aujourd'hui relue en élan dans une variante (r-28 l02 = f2-01 l02).
  - Vérifier à la main : `python -I -X utf8 originaux.py <lecture.md> …` liste chaque ligne d'élan, sa source et son mode. Le 06/12 : 56 lignes d'élan sur 56 dans les quatre textes v4 (42 exactes, 6 coupées, 3 proches, 3 approchées, 2 de la séance).
- **Variantes (`prepare.py`, `variantes()`)** : un bloc est la variante d'un autre si son intention dit « variante » et nomme un bloc (« variante de f2-03 », « la première ligne de f2-01, en variante », « variante de la toute fin (a5-06) », tiret insécable compris) ; sinon, s'il partage une ligne avec un bloc plus haut et qu'une de ses lignes neuves en est proche (60 % des mots) : r-30 et f2-02.
- La page de test d'un affichage se prépare sur une copie (dossier du labo), avec `PROMPTEUR_TEXTES`, `PROMPTEUR_ETAT` et `PROMPTEUR_STUDIO`, sur un autre port : le serveur sert `prompteur.html` depuis le disque, donc **modifier celui du prompteur pendant une séance change la page de l'utilisateur au prochain rechargement**.
- **Le texte ouvert vit dans le serveur** (en mémoire, servi en `/texte.js`), pas dans le fichier `texte.js` : plusieurs serveurs (celui de l'utilisateur, ceux des tests) ne se le volent pas. `texte.js` sur le disque reste celui de `prepare.py`, pour les outils lancés à la main (`nettoie_voix.py`, `transcrit_whisper.py`), qui lisent les actes 0 et 1 par défaut.
  - L'analyse lancée par le serveur (`controle_voix.py`, qui lit le texte par `serveur.lire_texte()`) reçoit une copie du texte ouvert par la variable `PROMPTEUR_TEXTE` : les lignes voisines sont celles du bon texte.
- **Ne jamais mélanger deux dossiers de prises** : toute écriture de la page porte l'identifiant de son texte (`X-Lecture`) ; le serveur refuse (409) si ce n'est plus le sien, et refuse une prise d'un bloc absent du texte ouvert. Une page restée ouverte sur l'ancien texte n'écrit donc jamais dans le nouveau dossier.
  - La mise en file de l'analyse d'une nouvelle prise se fait sous le même verrou que l'écriture : un changement de texte attend son analyse.
- **Un refus doit lire le corps de la demande avant de répondre** : sinon, pour une prise de quelques centaines de Ko, le client voit la connexion coupée (`ECONNRESET`, « Failed to fetch ») au lieu du message.
- **Capture sans perte (30/11/2026).** L'ancien enregistreur (ScriptProcessor dans un AudioContext forcé à 48 kHz) perdait ou doublait des morceaux de 128 échantillons : des « petites coupures » à l'écoute (environ 5 par minute avec le DJI, 0,85 avec le A50).
  - Deux causes, mesurées au faux micro sur un sinus pur (une rupture = une pointe du résidu de la prédiction linéaire, à l'échantillon près) :
    1. le ScriptProcessor tourne sur le fil principal : quand la page est occupée (texte, Vosk, défilement), des tampons se perdent. Contexte à la fréquence de la piste : 0 rupture au repos, 69 en 30 s avec une charge ;
    2. la conversion entre l'horloge (et la fréquence) du micro et celle du contexte audio, qui suit la sortie son : 58 ruptures en 38 s **sans aucune charge** quand le contexte est forcé à 48 kHz et la piste à 44,1 kHz. C'est le cas du DJI (son horloge n'est pas celle de la carte son).
  - **Choix : lire la piste du micro elle-même** (`MediaStreamTrackProcessor`). Pas d'AudioContext sur ce chemin, donc ni horloge de rendu ni conversion ; les trames de 10 ms attendent dans le flux quand le fil principal est pris ; chaque trame est horodatée, ce qui donne un compteur exact du son perdu. C'est plus simple qu'un AudioWorklet plus un worker plus un MediaRecorder recalé, et c'est le seul chemin à zéro rupture dans les mesures.
  - Mesures sur 170 s, avec une charge lourde (calcul de 150 ms toutes les 400 ms, défilement toutes les 700 ms, blocage de 600 ms toutes les 3 s) : **ancien 867 ruptures (828 sur un multiple de 128), nouveau 0**. L'AudioWorklet (contexte à la fréquence de la piste) donne encore 2 ruptures en 60 s, d'une trame de 10 ms, à la conversion d'horloge : il ne reste qu'en secours (`?capture=worklet`, ou navigateur sans `MediaStreamTrackProcessor`).
  - **`AudioData` ne dit plus rien après `close()`** (`sampleRate` vaut 0) : lire fréquence et horodatage avant.
  - Les trames sont en stéréo chez certains micros : la moyenne des canaux, comme le faisait Web Audio.
  - Le micro donne sa fréquence (le faux micro de Chrome : 44,1 kHz). Vosk et la coupe travaillent à cette fréquence ; chaque prise est convertie en 48 kHz par `decodeAudioData` d'un `OfflineAudioContext` (le rééchantillonneur de qualité de Chrome, hors ligne), parce que `nettoie_voix.py` et le mix exigent 48 kHz.
  - Un trou dans les horodatages est remplacé par autant de silence (Vosk compris) : les positions des coupes restent celles du temps réel.
- **Une coupe n'attend jamais ses horaires à l'aveugle** : si un souffle remplit la pause entre deux phrases, la page ne voit pas 0,25 s de silence et ne demandait pas le résultat final à Vosk ; la ligne était coupée à l'échéance (5 s) sans horaires, au milieu de « super-intelligence ». Après 1,5 s d'attente, le résultat final est demandé quand même. Et le dernier mot peut finir jusqu'à 2 s après la validation (avec la grammaire, Vosk complète un long mot avant qu'il soit fini de dire).
- **Deux micros (30/11/2026)** : les horodatages des trames (`AudioData.timestamp`) des deux pistes sont sur la même horloge ; chaque trame garde (indice, horodatage), ce qui relie un instant d'un flux à l'autre sans cumuler la dérive. La latence diffère d'un périphérique à l'autre : la corrélation croisée de chaque prise (grossière au 1/16, puis à l'échantillon, en valeur absolue au cas où un micro serait de polarité inverse) donne le décalage exact. Mesuré avec deux faux micros et un retard connu de 37 ms ajouté au second : retrouvé à ±1 ms, et le second fichier tombe à 0 échantillon du principal ; 0 coupure sur les deux flux en 60 s sous charge.
- Variables pour les tests : `PROMPTEUR_TEXTES` (autre `textes.json`, pour des dossiers de prises copiés), `PROMPTEUR_ETAT` (autre `dernier_texte.json`), `PROMPTEUR_STUDIO` (dossier du studio, pour un serveur copié ailleurs). Le nom du faux micro de Chrome est « Fake Default Audio Input » ; Chrome en offre aussi « Fake Audio Input 1 » et « 2 », qui jouent le même fichier : de quoi tester les deux micros.
