# -*- coding: utf-8 -*-
"""Serveur local du prompteur : sert la page et garde les prises de voix, ligne par ligne.

Usage : python -I pipeline/son/prompteur/serveur.py [--lecture TEXTE.md] [--racine DOSSIER] [--port 8778]

Bibliothèque standard seulement. Écoute seulement sur 127.0.0.1.

Textes de lecture et dossiers de prises : un dossier par texte, pour ne jamais mélanger les prises.
  Le serveur ouvre un texte (videos/*/script/lecture_*.md) et le dossier de prises qui va avec : textes.json
  (« dossiers », relatifs au dossier de la vidéo), sinon son/voix/<nom> pour lecture_<nom>.md. La page en change
  (POST /texte) ; le choix est retenu dans dernier_texte.json pour le prochain lancement.
  Au démarrage : --lecture (et --racine si donnée) ; sinon --racine seule, avec les actes 0 et 1 (comme avant) ;
  sinon le dernier texte choisi ; sinon les actes 0 et 1. Variables pour les tests : PROMPTEUR_TEXTES (textes.json),
  PROMPTEUR_ETAT (dernier_texte.json), PROMPTEUR_STUDIO (dossier du studio).
  Le texte ouvert est servi en /texte.js depuis la mémoire : texte.js sur le disque (prepare.py) ne change pas.

Points d'accès :
  GET  /texte.js                            le texte ouvert (window.PROMPTEUR = {source, lecture, blocs})
  GET  /textes                              les textes de lecture disponibles et leur dossier de prises
  POST /texte?lecture=<identifiant>         ouvre un autre texte et son dossier de prises (index, qualité,
                                            modifications, analyse) ; attend la fin d'une analyse en cours (20 s
                                            au plus), sinon refuse (409). La page se recharge ensuite.
  Toute écriture envoyée avec X-Lecture (identifiant du texte de la page) est refusée (409) si le serveur a un
  autre texte ouvert, et une prise d'un bloc absent du texte ouvert aussi : une page restée ouverte sur l'ancien
  texte n'écrit jamais dans le nouveau dossier.
  GET  /prises                              index JSON des prises, choix, assemblages et modifications ; aussi
                                            « qualite » (contenu de qualite.json, ou null) et « analyse »
                                            ({active, en_cours, attente : prises « bloc/ligne/k » en file ou en cours})
  GET  /prise?bloc=a1-03&ligne=3&k=2        une prise (WAV), pour la réécouter
  GET  /assemblage?bloc=a1-03               le bloc assemblé (WAV)
  POST /prise?bloc=a1-03&ligne=3            corps = WAV mono 24 bits ; écrit <racine>/<bloc>/<bloc>_l03_p<k>.wav
       en-têtes facultatifs (encodés en URL) : X-Texte (texte lu), X-Transcription (ce que Vosk a entendu),
       X-Mode (« suivi » ou « libre »), X-Methode (comment la coupe a été trouvée), X-Micro (nom du micro),
       X-Perte-Ms (son perdu par la capture pendant la prise, en ms : « perte_ms » dans index.json)
       puis met l'analyse de la prise en file (voir plus bas) ; la réponse n'attend pas l'analyse
  POST /prise2?bloc=…&ligne=…&k=…           deux micros : le même passage pris par le second micro, déjà aligné par la page ;
                                            écrit <bloc>_lNN_pK_m2.wav à côté de la prise K, et ajoute à son entrée de
                                            index.json : micro2, decalage_ms, correlation (en-têtes X-Micro, X-Decalage-Ms,
                                            X-Correlation), perte2_ms (X-Perte-Ms). Ni analyse ni assemblage : le principal seul.
                                            GET /prise?…&k=…&m=2 le rend.
  POST /choisir?bloc=…&ligne=…&prise=…      prise=0 : revenir à « la dernière »
  POST /assembler?bloc=…[&blanc=0.25&blanc_long=0.6]
                                            écrit <racine>/<bloc>_moi.wav (prises choisies, sinon les dernières)
  POST /modifier?bloc=…&ligne=…             corps = nouveau texte (UTF-8) ; corps vide ou &retablir=1 : texte d'origine
  POST /qualite?bloc=…&ligne=…&prise=…&ignorer=1|0
                                            marque (1) ou démarque (0) la prise « ignorée » dans qualite.json :
                                            son drapeau disparaît, et le reste quand on recalcule
  POST /qualite?bloc=…&ligne=…&prise=…&manuel=1|0
                                            signalement à la main (« manuel » dans qualite.json) : la prise est
                                            « à refaire », quoi qu'en dise le contrôle, même ignorée. Une prise pas
                                            encore contrôlée mais en file d'analyse est marquée dès la fin de son analyse.
  GET  /original?id=N                       la prise d'origine (séances passées) d'une ligne d'élan, coupée s'il le faut :
                                            N vient de « originaux » dans /texte.js (originaux.py). Lecture seule.
  GET  /lexique                             les mots que connaît le modèle Vosk (JSON), pour que la page construise
                                            la grammaire de la reconnaissance avec l'orthographe exacte du modèle
Tout le reste est servi depuis le dossier du prompteur (fichiers seulement, pas de liste de dossier).

Contrôle de qualité des prises (drapeaux ⚑ de la page) :
  pipeline/son/controle_voix.py écrit <racine>/qualite.json. Il a besoin de numpy : le serveur le lance avec le Python
  de la variable d'environnement PROMPTEUR_PYTHON_NUMPY, sinon avec celui de Blender 5.3 s'il est installé. Sans l'un
  ni l'autre (ou sans controle_voix.py), pas d'analyse : le prompteur marche comme avant, et la console le dit.
  Au démarrage, une analyse des prises pas encore contrôlées ; puis une analyse par nouvelle prise
  (« --prise bloc/ligne/k »). Un seul fil de travail, une analyse à la fois, en sous-processus.
  qualite.json a deux auteurs, l'analyse et POST /qualite. Pour qu'ils ne s'écrasent pas, le serveur n'ouvre jamais
  ce fichier pendant qu'une analyse tourne (sous Windows, une lecture ferait aussi échouer son remplacement) :
  GET /prises sert alors la dernière version lue, et un « ignorer » reçu à ce moment attend en mémoire. Il est écrit
  dès la fin de l'analyse, sur une relecture du fichier faite juste avant d'écrire.
"""
import argparse
import datetime
import glob
import http.server
import importlib.util
import io
import json
import os
import re
import struct
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.parse
import wave

ICI = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.environ.get("PROMPTEUR_STUDIO") or os.path.dirname(os.path.dirname(os.path.dirname(ICI)))
VIDEOS = os.path.join(STUDIO, "videos")
LECTURE_DEFAUT = os.path.join(VIDEOS, "01-ai2040-plan-a", "script", "lecture_actes0-1.md")
RACINE_DEFAUT = os.path.join(STUDIO, "videos", "01-ai2040-plan-a", "son", "voix", "moi")
CONFIG_TEXTES = os.environ.get("PROMPTEUR_TEXTES") or os.path.join(ICI, "textes.json")
ETAT = os.environ.get("PROMPTEUR_ETAT") or os.path.join(ICI, "dernier_texte.json")
# dossier des prises de chaque texte, relatif au dossier de la vidéo (textes.json complète ou remplace ces valeurs)
DOSSIERS_DEFAUT = {"lecture_actes0-1.md": "son/voix/moi", "lecture_test_micro.md": "son/voix/test_micro"}
ATTENTE_ANALYSE = 20                  # secondes : changer de texte attend au plus la fin d'une analyse en cours
TEXTE_JS = os.path.join(ICI, "texte.js")
CONTROLE = os.path.join(STUDIO, "pipeline", "son", "controle_voix.py")
PYTHON_BLENDER = r"C:\Program Files\Blender Foundation\Blender 5.3\5.3\python\bin\python.exe"
MODELE = os.path.join(ICI, "modele", "vosk-model-small-fr-0.22.tar.gz")

MAX_ENVOI = 20 * 1024 * 1024          # 20 Mo par envoi
MAX_TEXTE = 4000                      # caractères d'une ligne réécrite
MAX_DUREE_PRISE = 120.0               # secondes
DUREE_MAX_ANALYSE = 300               # secondes : au-delà, l'analyse est abandonnée
RE_BLOC = re.compile(r"[a-z]{1,3}[0-9]?-[0-9]{2}[a-z]?")
RE_ENTIER = re.compile(r"[0-9]{1,4}")
RE_NOTE = re.compile(r"\*\([^)]*\)\*|(?<!\*)\*(?!\*)[^*]+(?<!\*)\*(?!\*)")
VERROU = threading.Lock()


def maintenant():
    return datetime.datetime.now().isoformat(timespec="seconds")


def journal(texte):
    try:
        sys.stderr.write("[%s] %s\n" % (datetime.datetime.now().strftime("%H:%M:%S"), texte))
        sys.stderr.flush()
    except Exception:
        pass


def remplacer(tmp, cible, essais=20):
    """os.replace, avec quelques essais : sous Windows, il échoue si un autre programme lit la cible à cet instant
    (l'analyse de qualité lit index.json pendant qu'on enregistre)."""
    for i in range(essais):
        try:
            os.replace(tmp, cible)
            return
        except PermissionError:
            if i == essais - 1:
                raise
            time.sleep(0.05)


class Refus(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


# ---------------------------------------------------------------- chemins sûrs
class Depot:
    """Toutes les lectures et écritures des prises passent par ici, et restent sous la racine."""

    def __init__(self, racine):
        self.racine = os.path.realpath(racine)

    def chemin(self, *morceaux):
        p = os.path.realpath(os.path.join(self.racine, *morceaux))
        if p != self.racine and not p.startswith(self.racine + os.sep):
            raise Refus(403, "chemin hors de la racine")
        return p

    # -- index des choix et des métadonnées
    def lire_json(self, nom, defaut):
        p = self.chemin(nom)
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return defaut
        except (OSError, ValueError) as e:
            print(f"[serveur] {nom} illisible ({e}) : je repars de zéro pour ce fichier", file=sys.stderr)
            return defaut

    def ecrire_json(self, nom, data):
        os.makedirs(self.racine, exist_ok=True)
        p = self.chemin(nom)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        remplacer(tmp, p)

    def index(self):
        d = self.lire_json("index.json", {})
        if not isinstance(d, dict):
            d = {}
        d.setdefault("version", 1)
        d.setdefault("blocs", {})
        return d

    def modifications(self):
        d = self.lire_json("modifications.json", {})
        if not isinstance(d, dict):
            d = {}
        d.setdefault("version", 1)
        d.setdefault("blocs", {})
        return d

    # -- prises sur le disque (elles font foi : un fichier effacé à la main disparaît de l'index)
    def nom_prise(self, bloc, ligne, k):
        return f"{bloc}_l{ligne:02d}_p{k}.wav"

    def nom_prise2(self, bloc, ligne, k):
        """la même prise par le second micro (deux micros) : jamais prise pour une prise (motif de prises_du_disque)"""
        return f"{bloc}_l{ligne:02d}_p{k}_m2.wav"

    def prises_du_disque(self, bloc=None):
        """{bloc: {ligne: [k, ...]}} d'après les fichiers."""
        out = {}
        if not os.path.isdir(self.racine):
            return out
        noms = [bloc] if bloc else sorted(os.listdir(self.racine))
        for b in noms:
            if not RE_BLOC.fullmatch(b):
                continue
            dossier = self.chemin(b)
            if not os.path.isdir(dossier):
                continue
            motif = re.compile(re.escape(b) + r"_l([0-9]{2,4})_p([0-9]{1,4})\.wav")
            for f in os.listdir(dossier):
                m = motif.fullmatch(f)
                if m:
                    out.setdefault(b, {}).setdefault(int(m.group(1)), []).append(int(m.group(2)))
        for b in out.values():
            for l in b.values():
                l.sort()
        return out


# ---------------------------------------------------------------- WAV
def lire_wav(octets):
    """Vérifie un WAV PCM mono et rend (fréquence, largeur en octets, trames brutes)."""
    try:
        with wave.open(io.BytesIO(octets), "rb") as w:
            nc, sw, sr, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            brut = w.readframes(n)
    except (wave.Error, EOFError, ValueError) as e:
        raise Refus(400, f"WAV illisible : {e}")
    if nc != 1:
        raise Refus(400, f"WAV en {nc} canaux, mono attendu")
    if sw != 3:
        raise Refus(400, f"WAV en {sw * 8} bits, 24 bits attendus")
    if not 8000 <= sr <= 192000:
        raise Refus(400, f"fréquence inattendue : {sr} Hz")
    if n == 0 or len(brut) != n * sw:
        raise Refus(400, "WAV vide ou tronqué")
    if n / sr > MAX_DUREE_PRISE:
        raise Refus(413, f"prise trop longue ({n / sr:.0f} s, {MAX_DUREE_PRISE:.0f} s au plus)")
    return sr, sw, brut


def ecrire_wav(chemin, sr, brut24):
    tmp = chemin + ".tmp"
    with wave.open(tmp, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(3)
        w.setframerate(sr)
        w.writeframes(brut24)
    os.replace(tmp, chemin)


def reechantillonner24(brut, sr_de, sr_vers):
    """Interpolation linéaire, 24 bits -> 24 bits (cas rare : la carte son a changé de fréquence)."""
    n = len(brut) // 3
    x = [int.from_bytes(brut[i * 3:i * 3 + 3], "little", signed=True) for i in range(n)]
    m = max(1, int(round(n * sr_vers / sr_de)))
    out = bytearray(m * 3)
    pas = sr_de / sr_vers
    for j in range(m):
        t = j * pas
        i = int(t)
        f = t - i
        a = x[min(i, n - 1)]
        b = x[min(i + 1, n - 1)]
        v = int(round(a + (b - a) * f))
        out[j * 3:j * 3 + 3] = max(-8388608, min(8388607, v)).to_bytes(3, "little", signed=True)
    return bytes(out)


# ---------------------------------------------------------------- texte de lecture
TEXTE = None          # le texte ouvert, dans le serveur : {"lecture", "chemin", "racine", "donnees"}
INSTANTANE = None     # sa copie en JSON pour l'analyse (variable PROMPTEUR_TEXTE du sous-processus)


def lire_texte():
    """{id de bloc: bloc} du texte ouvert. Dans le serveur : le texte choisi, en mémoire. Dans l'analyse lancée par le
    serveur : sa copie (variable PROMPTEUR_TEXTE). Ailleurs (outils lancés à la main) : texte.js de prepare.py."""
    if TEXTE is not None:
        return {b["id"]: b for b in TEXTE["donnees"]["blocs"]}
    copie = os.environ.get("PROMPTEUR_TEXTE", "")
    try:
        if copie and os.path.isfile(copie):
            with open(copie, encoding="utf-8") as f:
                d = json.load(f)
        else:
            s = open(TEXTE_JS, encoding="utf-8").read()
            d = json.loads(s[s.index("=") + 1:].strip().rstrip(";"))
        return {b["id"]: b for b in d.get("blocs", [])}
    except (OSError, ValueError) as e:
        raise Refus(500, f"texte.js illisible ({e}) : relance prepare.py")


def module_prepare():
    """prepare.py (lecture des textes) : chargé par son chemin, le serveur tourne en mode isolé (python -I)"""
    spec = importlib.util.spec_from_file_location("prepare_prompteur", os.path.join(ICI, "prepare.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def ident_texte(chemin):
    """identifiant d'un texte ou d'un dossier : chemin relatif au studio, avec des « / » (absolu s'il est ailleurs)"""
    p, s = os.path.realpath(chemin), os.path.realpath(STUDIO)
    return (os.path.relpath(p, s) if p.lower().startswith(s.lower() + os.sep) else p).replace("\\", "/")


def config_textes():
    d = dict(DOSSIERS_DEFAUT)
    try:
        with open(CONFIG_TEXTES, encoding="utf-8") as f:
            c = json.load(f)
        if isinstance(c, dict) and isinstance(c.get("dossiers"), dict):
            d.update({k: v for k, v in c["dossiers"].items() if isinstance(v, str) and v.strip()})
    except FileNotFoundError:
        pass
    except (OSError, ValueError) as e:
        journal(f"[textes] {CONFIG_TEXTES} illisible ({e}) : je prends les dossiers par défaut")
    return d


def racine_de(chemin):
    """dossier des prises d'un texte de lecture : textes.json (par identifiant, sinon par nom de fichier),
    sinon son/voix/<nom> pour lecture_<nom>.md, dans le dossier de la vidéo"""
    video = os.path.dirname(os.path.dirname(os.path.realpath(chemin)))
    nom, cfg = os.path.basename(chemin), config_textes()
    d = cfg.get(ident_texte(chemin)) or cfg.get(nom)
    if not d:
        m = re.fullmatch(r"lecture_(.+)\.md", nom)
        d = "son/voix/" + (m.group(1) if m else os.path.splitext(nom)[0])
    return os.path.normpath(os.path.join(video, d))


def description_texte(chemin, racine=None):
    racine = racine or racine_de(chemin)
    return {"id": ident_texte(chemin), "chemin": os.path.realpath(chemin),
            "video": os.path.basename(os.path.dirname(os.path.dirname(os.path.realpath(chemin)))),
            "nom": re.sub(r"^lecture_|\.md$", "", os.path.basename(chemin)), "racine": os.path.realpath(racine),
            "dossier": ident_texte(racine)}


def textes_archives():
    """textes déjà enregistrés ou de test (textes.json « archives », par nom de fichier ou identifiant) : cachés de la liste"""
    try:
        with open(CONFIG_TEXTES, encoding="utf-8") as f:
            a = json.load(f).get("archives", [])
        return {x for x in a if isinstance(x, str)}
    except (OSError, ValueError, AttributeError):
        return set()


def textes_disponibles():
    """tous les textes de lecture ; ceux de textes.json « archives » portent archive=True (la page les cache par défaut)"""
    arch = textes_archives()
    out = []
    for p in sorted(glob.glob(os.path.join(VIDEOS, "*", "script", "lecture_*.md"))):
        t = description_texte(p); t["archive"] = os.path.basename(p) in arch or ident_texte(p) in arch; out.append(t)
    if TEXTE is not None:   # le texte ouvert garde son dossier (--racine), même s'il vient d'ailleurs
        ouvert = description_texte(TEXTE["chemin"], TEXTE["racine"])
        ouvert["archive"] = any(t["archive"] for t in out if t["id"] == TEXTE["lecture"])
        out = [t for t in out if t["id"] != TEXTE["lecture"]] + [ouvert]
        out.sort(key=lambda t: t["id"])
    return out


def charger_texte(chemin):
    if not os.path.isfile(chemin):
        raise Refus(404, f"texte de lecture introuvable : {chemin}")
    try:
        d = module_prepare().donnees(chemin, ident_texte(chemin))
    except (OSError, UnicodeDecodeError) as e:
        raise Refus(400, f"texte de lecture illisible ({e})")
    if not d["blocs"]:
        raise Refus(400, "aucun bloc dans ce texte de lecture (« ### id · titre », puis des lignes « > … »)")
    return d


def installer_texte(chemin, racine, donnees):
    global TEXTE
    TEXTE = {"lecture": donnees["lecture"], "chemin": os.path.realpath(chemin), "racine": os.path.realpath(racine), "donnees": donnees}
    if INSTANTANE:
        tmp = INSTANTANE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(donnees, f, ensure_ascii=False)
        remplacer(tmp, INSTANTANE)


ORIGINAUX = []        # morceaux servis par /original : [(fichier, début, fin)], refaits à chaque /texte.js


def module_originaux():
    spec = importlib.util.spec_from_file_location("originaux_prompteur", os.path.join(ICI, "originaux.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def calculer_originaux():
    """« originaux » de chaque bloc (lignes d'élan → prise d'origine) ; les dossiers des textes pas archivés de la même
    vidéo (la séance en cours) ne servent qu'à défaut. Sans originaux.py, rien : la page cache les boutons."""
    global ORIGINAUX
    if TEXTE is None or not os.path.isfile(os.path.join(ICI, "originaux.py")):
        return
    video = os.path.dirname(os.path.dirname(TEXTE["chemin"]))
    voix = os.path.join(video, "son", "voix")
    # la séance en cours : le dossier du texte ouvert et ceux des textes de la même famille pas encore archivés
    # (lecture_v4_fin.md → lecture_v4_*.md) ; leurs prises ne servent qu'à défaut (une ligne neuve relue ailleurs en élan)
    exclus = {TEXTE["racine"]}
    nom = re.sub(r"^lecture_|\.md$", "", os.path.basename(TEXTE["chemin"]))
    famille = nom.split("_")[0] + "_" if "_" in nom else None
    for t in textes_disponibles():
        meme_video = os.path.normcase(os.path.dirname(os.path.dirname(t["chemin"]))) == os.path.normcase(video)
        if famille and not t["archive"] and t["nom"].startswith(famille) and meme_video:
            exclus.add(t["racine"])
    try:
        ORIGINAUX, _ = module_originaux().pour_le_texte(TEXTE["donnees"]["blocs"], voix, sorted(exclus))
    except Exception as e:      # jamais bloquant : la page marche sans
        journal(f"[originaux] pas calculés ({e})")


def morceau_wav(chemin, debut, fin):
    """le WAV, ou son morceau [debut, fin] (secondes), avec 15 ms de fondu à chaque bord coupé"""
    with open(chemin, "rb") as f:
        octets = f.read()
    if debut is None:
        return octets
    with wave.open(io.BytesIO(octets)) as w:
        sr, nc, sw, n = w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()
        a, b = max(0, int(debut * sr)), min(n, int(fin * sr))
        w.setpos(a)
        brut = bytearray(w.readframes(max(0, b - a)))
    if sw == 3 or sw == 2:
        pas, nf = sw * nc, int(0.015 * sr)
        total = len(brut) // pas
        for i in list(range(min(nf, total))) + list(range(max(0, total - nf), total)):
            g = min(i, total - 1 - i) / nf
            if g >= 1:
                continue
            for c in range(nc):
                o = i * pas + c * sw
                v = int.from_bytes(brut[o:o + sw], "little", signed=True)
                brut[o:o + sw] = int(v * g).to_bytes(sw, "little", signed=True)
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(nc); w.setsampwidth(sw); w.setframerate(sr); w.writeframes(bytes(brut))
    return out.getvalue()


def lire_etat():
    try:
        with open(ETAT, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def sauver_etat():
    try:
        tmp = ETAT + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            impose = os.path.normcase(TEXTE["racine"]) != os.path.normcase(racine_de(TEXTE["chemin"]))
            # le dossier n'est retenu que s'il a été imposé (--racine) : sinon textes.json décide au prochain lancement
            json.dump({"lecture": TEXTE["chemin"], "racine": TEXTE["racine"] if impose else None, "date": maintenant()}, f, ensure_ascii=False, indent=1)
        remplacer(tmp, ETAT)
    except OSError as e:
        journal(f"[textes] choix du texte pas retenu ({e})")


def analyser_ligne(texte):
    """(muette, finit_par_blanc) : une ligne muette n'a que des notes ou de la ponctuation."""
    sans_notes = RE_NOTE.sub(" ", texte).strip()
    muette = not re.search(r"\w", sans_notes.replace("‖", " ").replace("*", " "))
    return muette, sans_notes.endswith("‖")


def lignes_du_bloc(depot, bloc):
    """Lignes du bloc telles qu'affichées : texte de référence, avec les réécritures appliquées."""
    blocs = lire_texte()
    if bloc not in blocs:
        raise Refus(404, f"bloc inconnu dans texte.js : {bloc}")
    mods = depot.modifications()["blocs"].get(bloc, {})
    out = []
    for i, t in enumerate(blocs[bloc]["lignes"], 1):
        m = mods.get(str(i))
        if m and m.get("texte") is not None and m.get("origine") == t:
            t = m["texte"]
        out.append(t)
    return out


# ---------------------------------------------------------------- lexique du modèle Vosk (grammaire de la page)
SPECIAUX = {"<eps>", "!SIL", "#0", "<s>", "</s>"}


def lire_symboles(data):
    """Table des symboles de sortie d'un FST OpenFst binaire (en-tête, puis tables d'entrée et de sortie)."""
    pos = [0]

    def lire(fmt):
        v = struct.unpack_from(fmt, data, pos[0])[0]
        pos[0] += struct.calcsize(fmt)
        return v

    def chaine():
        n = lire("<i")
        if not 0 <= n <= 4096:
            raise ValueError("chaîne invalide dans le FST")
        v = data[pos[0]:pos[0] + n]
        pos[0] += n
        return v.decode("utf-8")

    if lire("<i") != 2125659606:
        raise ValueError("ce n'est pas un FST OpenFst")
    chaine(); chaine()                       # type de FST, type d'arc
    lire("<i"); flags = lire("<i")           # version, drapeaux
    lire("<Q"); lire("<q"); lire("<q"); lire("<q")   # propriétés, état de départ, états, arcs
    tables = []
    for bit in (1, 2):                       # 1 : symboles d'entrée, 2 : symboles de sortie
        if not flags & bit:
            continue
        if lire("<i") != 2125658996:
            raise ValueError("table de symboles invalide")
        chaine(); lire("<q"); n = lire("<q")
        if not 0 <= n <= 5_000_000:
            raise ValueError("table de symboles invalide")
        mots = []
        for _ in range(n):
            mots.append(chaine()); lire("<q")
        tables.append(mots)
    if not tables:
        raise ValueError("le FST n'a pas de table de mots")
    return tables[-1]


class Lexique:
    """Les mots du modèle : graph/words.txt s'il est dans l'archive, sinon la table de sortie de graph/Gr.fst
    (modèles légers « lookahead », comme vosk-model-small-fr-0.22). Lu une fois, à la première demande (0,2 s)."""
    verrou = threading.Lock()
    corps = None

    @classmethod
    def json(cls):
        with cls.verrou:
            if cls.corps is None:
                t0 = time.monotonic()
                mots = None
                try:
                    with tarfile.open(MODELE, "r:gz") as tf:
                        membres = {m.name.split("/", 1)[-1]: m for m in tf if m.isfile()}
                        if "graph/words.txt" in membres:
                            texte = tf.extractfile(membres["graph/words.txt"]).read().decode("utf-8")
                            mots = [l.split()[0] for l in texte.splitlines() if l.strip()]
                        elif "graph/Gr.fst" in membres:
                            mots = lire_symboles(tf.extractfile(membres["graph/Gr.fst"]).read())
                except (OSError, tarfile.TarError, ValueError, struct.error, UnicodeDecodeError) as e:
                    raise Refus(503, f"lexique du modèle illisible ({e})")
                if not mots:
                    raise Refus(503, "lexique du modèle introuvable dans l'archive")
                mots = [m for m in mots if m not in SPECIAUX]
                cls.corps = json.dumps({"modele": os.path.basename(MODELE), "mots": mots}, ensure_ascii=False).encode("utf-8")
                journal(f"[lexique] {len(mots)} mots du modèle lus ({time.monotonic() - t0:.1f} s)")
            return cls.corps


# ---------------------------------------------------------------- contrôle de qualité (qualite.json)
def python_numpy():
    """(Python avec numpy, ou None ; d'où il vient, ou pourquoi il manque)"""
    v = os.environ.get("PROMPTEUR_PYTHON_NUMPY", "").strip().strip('"')
    if v:
        if os.path.isfile(v):
            return v, f"PROMPTEUR_PYTHON_NUMPY ({v})"
        return None, f"PROMPTEUR_PYTHON_NUMPY pointe vers un fichier absent ({v})"
    if os.path.isfile(PYTHON_BLENDER):
        return PYTHON_BLENDER, "Python de Blender 5.3"
    return None, "pas de Python avec numpy (ni PROMPTEUR_PYTHON_NUMPY, ni Blender 5.3)"


class Qualite:
    """File d'analyse des prises (controle_voix.py, une à la fois, dans un seul fil) et accès à qualite.json.

    Le serveur n'ouvre jamais qualite.json pendant qu'une analyse tourne (voir la docstring du module)."""

    def __init__(self, depot, python=None, script=None):
        self.depot = depot
        self.python, self.script = python, script
        self.active = bool(python and script)
        self.cond = threading.Condition()
        self.file = []          # tâches en attente : None = prises pas encore contrôlées, "bloc/ligne/k" = une prise
        self.courantes = []     # tâches de l'analyse en cours
        self.en_cours = False
        self.attente = {}       # (bloc, ligne, k) -> {"ignoree"|"manuel": bool} : marques pas encore écrites
                                # (reçues pendant une analyse, ou sur une prise pas encore contrôlée mais en file)
        self.cache = None       # dernier qualite.json lu (jamais modifié sur place : remplacé)
        self.signature = None
        self.fil = None

    @staticmethod
    def entree(d, b, l, k):
        try:
            e = d["blocs"][b]["lignes"][str(l)]["prises"][str(k)]
        except (KeyError, TypeError):
            return None
        return e if isinstance(e, dict) else None

    def _chemin(self):
        return self.depot.chemin("qualite.json")

    def _relire(self):
        """sous self.cond et hors analyse : relit qualite.json s'il a changé"""
        p = self._chemin()
        try:
            st = os.stat(p)
        except FileNotFoundError:
            self.cache, self.signature = None, None
            return
        sig = (st.st_mtime_ns, st.st_size)
        if sig == self.signature:
            return
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError) as e:
            journal(f"[qualité] qualite.json illisible ({e}) : je garde la dernière version lue")
            return
        if isinstance(d, dict) and isinstance(d.get("blocs"), dict):
            self.cache, self.signature = d, sig

    def _attendue(self, b, l, k):
        """sous self.cond : la prise va-t-elle avoir un contrôle (en file ou en cours, ou prises pas encore contrôlées) ?"""
        if not self.active:
            return False
        taches = self.file + self.courantes
        if f"{b}/{l}/{k}" in taches:
            return True
        return None in taches and os.path.isfile(self.depot.chemin(b, self.depot.nom_prise(b, l, k)))

    def _ecrire_attente(self):
        """sous self.cond et hors analyse : écrit les marques en attente, sur une relecture faite juste avant.
        Une marque sur une prise qui n'a pas encore de contrôle attend la fin de son analyse (abandonnée si elle n'en aura pas)."""
        if not self.attente:
            self._relire()
            return
        p = self._chemin()
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except FileNotFoundError:
            d = None
        restantes, ecrire = {}, False
        for (b, l, k), champs in self.attente.items():
            e = self.entree(d, b, l, k) if d is not None else None
            if e is None:
                if self._attendue(b, l, k):
                    restantes[(b, l, k)] = champs
                else:
                    journal(f"[qualité] marque de {b}/{l}/{k} abandonnée : la prise n'a pas de contrôle")
                continue
            e.update(champs)
            ecrire = True
        if ecrire:
            self.depot.ecrire_json("qualite.json", d)
            st = os.stat(p)
            self.cache, self.signature = d, (st.st_mtime_ns, st.st_size)
        else:
            self._relire()
        self.attente = restantes

    def etat(self):
        """(contenu de qualite.json ou None, état de l'analyse) pour GET /prises"""
        with self.cond:
            if not self.en_cours:
                self._relire()
            d, attente = self.cache, {c: dict(v) for c, v in self.attente.items()}
            en_file = sorted(set(t for t in self.file + self.courantes if t))
            en_cours = self.en_cours or bool(self.file)
        if attente and (d is not None or any(v.get("manuel") for v in attente.values())):
            d = json.loads(json.dumps(d)) if d is not None else {"version": 1, "blocs": {}}   # copie : le cache ne change pas
            for (b, l, k), champs in attente.items():
                e = self.entree(d, b, l, k)
                if e is None:
                    if not champs.get("manuel"):
                        continue
                    # prise signalée à la main avant la fin de son analyse : la page montre déjà la marque
                    lp = d.setdefault("blocs", {}).setdefault(b, {}).setdefault("lignes", {}).setdefault(str(l), {})
                    e = lp.setdefault("prises", {}).setdefault(str(k), {"niveau": None, "raisons": [], "attente": True})
                e.update(champs)
        return d, {"active": self.active, "en_cours": en_cours and self.active, "attente": en_file}

    def marquer(self, b, l, k, champ, oui):
        """champ « ignoree » (le drapeau automatique est retiré) ou « manuel » (signalée à la main : à refaire)"""
        with self.cond:
            if not self.en_cours:
                self._relire()
            existe = self.cache is not None and self.entree(self.cache, b, l, k) is not None
            if not existe and not (champ == "manuel" and self._attendue(b, l, k)):
                raise Refus(404, f"pas de contrôle de qualité pour {b} ligne {l} prise p{k}")
            avant = self.attente.get((b, l, k))
            self.attente.setdefault((b, l, k), {})[champ] = oui
            res = {"bloc": b, "ligne": l, "prise": k, champ: oui, "ecrit": False}
            if self.en_cours or not existe:
                return res
            try:
                self._ecrire_attente()
            except (OSError, ValueError) as e:
                if avant is None:
                    self.attente.pop((b, l, k), None)
                else:
                    self.attente[(b, l, k)] = avant
                raise Refus(500, f"qualite.json n'a pas pu être écrit ({e})")
        res["ecrit"] = True
        return res

    def attendre_repos(self, delai):
        """attend qu'aucune analyse ne tourne ni n'attende (delai secondes au plus) ; True si c'est le cas"""
        fin = time.monotonic() + delai
        with self.cond:
            while self.en_cours or self.file:
                reste = fin - time.monotonic()
                if reste <= 0:
                    return False
                self.cond.wait(min(reste, 0.25))
        return True

    def changer(self, depot):
        """passe au dossier de prises d'un autre texte (sans analyse en cours ni en file)"""
        with self.cond:
            if self.en_cours or self.file:
                raise Refus(409, "une prise est en cours d'analyse : réessaie dans quelques secondes")
            try:
                self._ecrire_attente()   # les marques encore en mémoire vont dans l'ancien dossier
            except (OSError, ValueError) as e:
                journal(f"[qualité] marques en attente perdues au changement de texte ({e})")
            self.attente, self.depot, self.cache, self.signature = {}, depot, None, None
            self._relire()
        if os.path.isfile(depot.chemin("index.json")):
            self.ajouter(None)   # les prises de ce dossier pas encore contrôlées

    # -- file d'analyse
    def demarrer(self):
        with self.cond:
            self._relire()   # lu avant la première analyse : la page a ses drapeaux même si elle arrive pendant celle-ci
        if self.active and self.fil is None:
            self.fil = threading.Thread(target=self._travail, name="analyse-qualite", daemon=True)
            self.fil.start()

    def ajouter(self, prise=None):
        """prise = "bloc/ligne/k", ou None pour les prises pas encore contrôlées"""
        if not self.active:
            return
        with self.cond:
            if prise is None or prise not in self.file:
                self.file.append(prise)
            self.cond.notify()

    def _travail(self):
        while True:
            with self.cond:
                while not self.file:
                    self.cond.wait()
                taches, self.file = self.file, []
                self.courantes, self.en_cours = taches, True
            try:
                if None in taches:
                    self._lancer([], "prises pas encore contrôlées")
                prises = [t for t in dict.fromkeys(taches) if t]
                if prises and self.active:
                    self._lancer(["--prise"] + prises, " ".join(prises))
            except Exception as e:   # le fil ne doit jamais s'arrêter
                journal(f"[qualité] erreur inattendue : {e!r}")
            finally:
                with self.cond:
                    self.en_cours, self.courantes = False, []
                    try:
                        self._ecrire_attente()
                    except (OSError, ValueError) as e:
                        journal(f"[qualité] « ignorer » en attente pas écrit ({e}) : nouvel essai après la prochaine analyse")

    def _lancer(self, args, quoi):
        cmd = [self.python, "-I", "-X", "utf8", self.script, "--racine", self.depot.racine] + args
        env = dict(os.environ)
        if INSTANTANE and os.path.isfile(INSTANTANE):
            env["PROMPTEUR_TEXTE"] = INSTANTANE   # lire_texte() de l'analyse : le texte ouvert, pas texte.js
        for essai in (1, 2):
            t0 = time.monotonic()
            try:
                r = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   cwd=os.path.dirname(self.script), timeout=DUREE_MAX_ANALYSE, env=env,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except subprocess.TimeoutExpired:
                journal(f"[qualité] analyse abandonnée après {DUREE_MAX_ANALYSE} s ({quoi})")
                return False
            except OSError as e:
                journal(f"[qualité] impossible de lancer {self.python} ({e}) : contrôle désactivé, le prompteur marche sans drapeaux")
                self.active = False
                return False
            sortie = r.stdout.decode("utf-8", "replace").strip().splitlines()
            erreur = r.stderr.decode("utf-8", "replace").strip()
            if r.returncode == 0:
                bilan = sortie[-1].split(" ; ")[0] if sortie else "fait"
                journal(f"[qualité] {quoi} : {bilan} ({time.monotonic() - t0:.1f} s)")
                return True
            if "No module named 'numpy'" in erreur:
                journal(f"[qualité] {self.python} n'a pas numpy : contrôle désactivé, le prompteur marche sans drapeaux")
                self.active = False
                return False
            derniere = erreur.splitlines()[-1] if erreur else f"code de sortie {r.returncode}"
            journal(f"[qualité] analyse en échec ({quoi}) : {derniere}" + (" ; nouvel essai" if essai == 1 else ""))
            if essai == 1:
                time.sleep(1)
        return False


# ---------------------------------------------------------------- serveur HTTP
class Prompteur(http.server.SimpleHTTPRequestHandler):
    depot = None
    qualite = None
    port = 8778
    server_version = "PrompteurStudio/1.0"

    def __init__(self, *a, **k):
        super().__init__(*a, directory=ICI, **k)

    # -- garde-fous communs
    def hotes_permis(self):
        return {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}

    def verifier_origine(self, ecriture):
        hote = (self.headers.get("Host") or "").strip().lower()
        if hote not in self.hotes_permis():
            raise Refus(403, "hôte refusé")
        origine = self.headers.get("Origin")
        if ecriture and origine is not None and origine.lower() not in {"http://" + h for h in self.hotes_permis()}:
            raise Refus(403, "origine refusée")

    def params(self):
        q = urllib.parse.urlsplit(self.path).query
        return {k: v[-1] for k, v in urllib.parse.parse_qs(q, keep_blank_values=True).items()}

    def p_bloc(self, p):
        b = p.get("bloc", "")
        if not RE_BLOC.fullmatch(b):
            raise Refus(400, "nom de bloc invalide")
        return b

    def p_entier(self, p, nom, mini, maxi):
        v = p.get(nom, "")
        if not RE_ENTIER.fullmatch(v) or not mini <= int(v) <= maxi:
            raise Refus(400, f"paramètre {nom} invalide")
        return int(v)

    def p_reel(self, p, nom, defaut, mini, maxi):
        if nom not in p or p[nom] == "":
            return defaut
        try:
            v = float(p[nom].replace(",", "."))
        except ValueError:
            raise Refus(400, f"paramètre {nom} invalide")
        if not mini <= v <= maxi:
            raise Refus(400, f"paramètre {nom} hors limites ({mini} à {maxi})")
        return v

    def lire_corps(self):
        lg = self.headers.get("Content-Length")
        if lg is None or not lg.isdigit():
            raise Refus(411, "longueur du corps manquante")
        lg = int(lg)
        if lg > MAX_ENVOI:
            raise Refus(413, "envoi trop gros (20 Mo au plus)")
        corps = self.rfile.read(lg)
        self.corps_lu = True
        if len(corps) != lg:
            raise Refus(400, "corps incomplet")
        return corps

    def entete_texte(self, nom, maxi=MAX_TEXTE):
        v = self.headers.get(nom)
        if not v:
            return ""
        return urllib.parse.unquote(v)[:maxi]

    def envoyer_json(self, data, code=200):
        corps = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corps)

    def envoyer_fichier(self, chemin, type_mime):
        try:
            with open(chemin, "rb") as f:
                corps = f.read()
        except FileNotFoundError:
            raise Refus(404, "fichier introuvable")
        self.send_response(200)
        self.send_header("Content-Type", type_mime)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corps)

    def vider_corps(self):
        """lit le corps d'une demande refusée avant de répondre : sinon le client voit la connexion coupée, pas le message"""
        if self.command != "POST" or getattr(self, "corps_lu", False):
            return
        lg = self.headers.get("Content-Length")
        if lg and lg.isdigit() and int(lg) <= MAX_ENVOI:
            try:
                self.rfile.read(int(lg))
            except OSError:
                pass
        self.corps_lu = True

    def refuser(self, e):
        self.vider_corps()
        self.log_message("refus %s : %s", e.code, e.message)
        self.envoyer_json({"erreur": e.message}, e.code)

    # -- pas de liste de dossier
    def list_directory(self, path):
        self.send_error(404, "pas de liste de dossier")
        return None

    def log_message(self, fmt, *args):
        if getattr(self, "command", "") == "GET" and "refus" not in fmt and not self.path.startswith(("/prise?", "/assemblage")):
            return  # les fichiers de la page : pas de bruit
        try:
            sys.stderr.write("[%s] %s\n" % (datetime.datetime.now().strftime("%H:%M:%S"), fmt % args))
            sys.stderr.flush()
        except Exception:
            pass

    # -- GET
    def do_GET(self):
        try:
            self.verifier_origine(False)
            chemin = urllib.parse.urlsplit(self.path).path
            if chemin == "/prises":
                return self.envoyer_json(self.etat())
            if chemin == "/prise":
                p = self.params()
                b, l, k = self.p_bloc(p), self.p_entier(p, "ligne", 1, 999), self.p_entier(p, "k", 1, 9999)
                nom = self.depot.nom_prise2(b, l, k) if p.get("m") == "2" else self.depot.nom_prise(b, l, k)
                return self.envoyer_fichier(self.depot.chemin(b, nom), "audio/wav")
            if chemin == "/texte.js":
                if TEXTE is None:
                    return super().do_GET()
                calculer_originaux()
                corps = ("window.PROMPTEUR = " + json.dumps(TEXTE["donnees"], ensure_ascii=False, indent=1) + ";\n").encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/javascript; charset=utf-8")
                self.send_header("Content-Length", str(len(corps)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(corps)
                return
            if chemin == "/original":
                n = self.p_entier(self.params(), "id", 0, 9999)
                if n >= len(ORIGINAUX):
                    raise Refus(404, "original inconnu : recharge la page")
                f, a, b = ORIGINAUX[n]
                try:
                    corps = morceau_wav(f, a, b)
                except FileNotFoundError:
                    raise Refus(404, "fichier de la prise d'origine introuvable")
                except (OSError, wave.Error, EOFError) as e:
                    raise Refus(500, f"prise d'origine illisible ({e})")
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(corps)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(corps)
                return
            if chemin == "/textes":
                ts = [{k: t.get(k, False) for k in ("id", "video", "nom", "dossier", "archive")} for t in textes_disponibles()]
                return self.envoyer_json({"courant": TEXTE and TEXTE["lecture"], "textes": ts})
            if chemin == "/lexique":
                corps = Lexique.json()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(corps)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(corps)
                return
            if chemin == "/assemblage":
                b = self.p_bloc(self.params())
                return self.envoyer_fichier(self.depot.chemin(f"{b}_moi.wav"), "audio/wav")
            if chemin == "/":
                self.send_response(302)
                self.send_header("Location", "/prompteur.html")
                self.end_headers()
                return
            return super().do_GET()
        except Refus as e:
            self.refuser(e)

    def do_HEAD(self):
        try:
            self.verifier_origine(False)
        except Refus as e:
            return self.refuser(e)
        return super().do_HEAD()

    # -- POST
    def do_POST(self):
        self.corps_lu = False
        try:
            self.verifier_origine(True)
            chemin = urllib.parse.urlsplit(self.path).path
            p = self.params()
            if chemin == "/texte":
                return self.envoyer_json(self.changer_texte(p))
            lu = urllib.parse.unquote(self.headers.get("X-Lecture") or "")
            if lu and TEXTE is not None and lu != TEXTE["lecture"]:
                raise Refus(409, f"la page montre un autre texte ({lu}) que celui du serveur ({TEXTE['lecture']}) : recharge-la (F5)")
            if chemin == "/prise":
                return self.envoyer_json(self.nouvelle_prise(p))
            if chemin == "/prise2":
                return self.envoyer_json(self.prise_seconde(p))
            if chemin == "/choisir":
                return self.envoyer_json(self.choisir(p))
            if chemin == "/assembler":
                return self.envoyer_json(self.assembler(p))
            if chemin == "/modifier":
                return self.envoyer_json(self.modifier(p))
            if chemin == "/qualite":
                return self.envoyer_json(self.marquer_qualite(p))
            raise Refus(404, "adresse inconnue")
        except Refus as e:
            self.refuser(e)

    # -- état complet : fichiers + index + modifications
    def etat(self):
        d = self.depot
        with VERROU:
            idx = d.index()
            disque = d.prises_du_disque()
            mods = d.modifications()
        blocs = {}
        for b, lignes in disque.items():
            ib = idx["blocs"].get(b, {})
            for l, ks in lignes.items():
                il = ib.get("lignes", {}).get(str(l), {})
                infos = il.get("prises", {})
                choisie = il.get("choisie")
                if choisie not in ks:
                    choisie = None
                prises = []
                for k in ks:
                    meta = dict(infos.get(str(k), {}))
                    meta["k"] = k
                    meta.setdefault("libre", False)
                    if "duree" not in meta:
                        try:
                            with wave.open(d.chemin(b, d.nom_prise(b, l, k)), "rb") as w:
                                meta["duree"] = round(w.getnframes() / w.getframerate(), 3)
                        except (OSError, wave.Error):
                            meta["duree"] = None
                    prises.append(meta)
                blocs.setdefault(b, {"lignes": {}})["lignes"][str(l)] = {"prises": prises, "choisie": choisie}
        for b, ib in idx["blocs"].items():
            a = ib.get("assemblage")
            if a and os.path.isfile(d.chemin(f"{b}_moi.wav")):
                blocs.setdefault(b, {"lignes": {}})["assemblage"] = a
        q, analyse = self.qualite.etat() if self.qualite else (None, {"active": False, "attente": []})
        return {"racine": d.racine, "lecture": TEXTE and TEXTE["lecture"], "blocs": blocs, "modifications": mods["blocs"],
                "qualite": q, "analyse": analyse}

    def changer_texte(self, p):
        """POST /texte : ouvre un autre texte de lecture et son dossier de prises"""
        ident = p.get("lecture", "")
        dispo = {t["id"]: t for t in textes_disponibles()}
        if ident not in dispo:
            raise Refus(404, "texte de lecture inconnu")
        t = dispo[ident]
        if TEXTE is None or ident != TEXTE["lecture"]:
            donnees = charger_texte(t["chemin"])
            if self.qualite and not self.qualite.attendre_repos(ATTENTE_ANALYSE):
                raise Refus(409, f"une prise est encore en cours d'analyse après {ATTENTE_ANALYSE} s : réessaie dans quelques secondes")
            with VERROU:   # aucune prise en cours d'écriture
                depot = Depot(t["racine"])
                if self.qualite:
                    self.qualite.changer(depot)
                Prompteur.depot = depot
                installer_texte(t["chemin"], t["racine"], donnees)
            sauver_etat()
            journal(f"[textes] texte ouvert : {ident} ; prises dans {Prompteur.depot.racine}")
        return {"lecture": TEXTE["lecture"], "racine": TEXTE["racine"], "dossier": ident_texte(TEXTE["racine"]),
                "blocs": len(TEXTE["donnees"]["blocs"])}

    def nouvelle_prise(self, p):
        d = self.depot
        b, l = self.p_bloc(p), self.p_entier(p, "ligne", 1, 999)
        if TEXTE is not None and b not in lire_texte():
            raise Refus(409, f"le bloc {b} n'est pas dans le texte ouvert ({TEXTE['lecture']}) : recharge la page")
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype not in ("audio/wav", "audio/x-wav", "audio/wave"):
            raise Refus(415, "type attendu : audio/wav")
        corps = self.lire_corps()
        sr, _, brut = lire_wav(corps)
        duree = round(len(brut) / 3 / sr, 3)
        try:
            perte = max(0, min(10 ** 6, int(float(self.headers.get("X-Perte-Ms") or 0))))
        except ValueError:
            perte = 0
        meta = {
            "duree": duree,
            "frequence": sr,
            "texte": self.entete_texte("X-Texte"),
            "transcription": self.entete_texte("X-Transcription"),
            "libre": self.entete_texte("X-Mode", 20) == "libre",
            "methode": self.entete_texte("X-Methode", 60),
            "micro": self.entete_texte("X-Micro", 200),
            "perte_ms": perte,
            "date": maintenant(),
        }
        with VERROU:
            dossier = d.chemin(b)
            os.makedirs(dossier, exist_ok=True)
            ks = d.prises_du_disque(b).get(b, {}).get(l, [])
            idx = d.index()
            il = idx["blocs"].setdefault(b, {}).setdefault("lignes", {}).setdefault(str(l), {"prises": {}, "choisie": None})
            deja = [int(x) for x in il.get("prises", {}) if x.isdigit()]
            k = max(ks + deja + [0]) + 1   # jamais réutiliser un numéro, même si un fichier a été effacé
            fichier = d.chemin(b, d.nom_prise(b, l, k))
            with open(fichier, "xb") as f:
                f.write(corps)
            il.setdefault("prises", {})[str(k)] = meta
            d.ecrire_json("index.json", idx)
            if self.qualite:
                self.qualite.ajouter(f"{b}/{l}/{k}")   # en file sous le verrou : un changement de texte attend son analyse
        self.log_message("prise %s ligne %d p%d (%.2f s%s%s%s)", b, l, k, duree, ", libre" if meta["libre"] else "",
                         ", " + meta["micro"] if meta["micro"] else "", f", SON PERDU {perte} ms" if perte else "")
        return {"bloc": b, "ligne": l, "k": k, "fichier": os.path.relpath(fichier, d.racine), **meta}

    def prise_seconde(self, p):
        """POST /prise2 : la prise K du second micro (deux micros)"""
        d = self.depot
        b, l, k = self.p_bloc(p), self.p_entier(p, "ligne", 1, 999), self.p_entier(p, "k", 1, 9999)
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype not in ("audio/wav", "audio/x-wav", "audio/wave"):
            raise Refus(415, "type attendu : audio/wav")
        corps = self.lire_corps()
        sr, _, brut = lire_wav(corps)

        def nombre(nom, mini, maxi):
            try:
                v = float(self.headers.get(nom) or "nan")
            except ValueError:
                return None
            return round(v, 3) if mini <= v <= maxi else None
        meta2 = {"micro2": self.entete_texte("X-Micro", 200), "decalage_ms": nombre("X-Decalage-Ms", -10000, 10000),
                 "correlation": nombre("X-Correlation", -1, 1), "perte2_ms": int(nombre("X-Perte-Ms", 0, 10 ** 6) or 0),
                 "duree2": round(len(brut) / 3 / sr, 3)}
        with VERROU:
            if not os.path.isfile(d.chemin(b, d.nom_prise(b, l, k))):
                raise Refus(404, f"prise principale introuvable : {b} ligne {l} p{k}")
            idx = d.index()
            e = idx["blocs"].get(b, {}).get("lignes", {}).get(str(l), {}).get("prises", {}).get(str(k))
            if not isinstance(e, dict):
                raise Refus(404, f"prise p{k} absente de index.json")
            fichier = d.chemin(b, d.nom_prise2(b, l, k))
            try:
                with open(fichier, "xb") as f:
                    f.write(corps)
            except FileExistsError:
                raise Refus(409, f"la prise p{k} du second micro existe déjà")
            e.update(meta2)
            d.ecrire_json("index.json", idx)
        self.log_message("prise %s ligne %d p%d, 2e micro (%s, décalage %s ms, corrélation %s)", b, l, k, meta2["micro2"], meta2["decalage_ms"], meta2["correlation"])
        return {"bloc": b, "ligne": l, "k": k, "fichier2": os.path.relpath(fichier, d.racine), **meta2}

    def marquer_qualite(self, p):
        b, l, k = self.p_bloc(p), self.p_entier(p, "ligne", 1, 999), self.p_entier(p, "prise", 1, 9999)
        champs = [(c, p[c]) for c in ("ignorer", "manuel") if c in p]
        if not champs:
            raise Refus(400, "paramètre ignorer ou manuel attendu (0 ou 1)")
        for c, v in champs:
            if v not in ("0", "1"):
                raise Refus(400, f"paramètre {c} invalide (0 ou 1)")
        if not self.qualite:
            raise Refus(503, "contrôle de qualité indisponible")
        res = {}
        for c, v in champs:
            r = self.qualite.marquer(b, l, k, "ignoree" if c == "ignorer" else "manuel", v == "1")
            ecrit = res.get("ecrit", True) and r["ecrit"]
            res.update(r)
            res["ecrit"] = ecrit
            quoi = ("ignorée" if v == "1" else "plus ignorée") if c == "ignorer" else ("signalée à la main" if v == "1" else "plus signalée à la main")
            self.log_message("qualité %s ligne %d p%d : %s%s", b, l, k, quoi, "" if r["ecrit"] else " (écrit après l'analyse en cours)")
        return res

    def choisir(self, p):
        d = self.depot
        b, l, k = self.p_bloc(p), self.p_entier(p, "ligne", 1, 999), self.p_entier(p, "prise", 0, 9999)
        with VERROU:
            ks = d.prises_du_disque(b).get(b, {}).get(l, [])
            if k and k not in ks:
                raise Refus(404, f"prise p{k} introuvable pour {b} ligne {l}")
            idx = d.index()
            il = idx["blocs"].setdefault(b, {}).setdefault("lignes", {}).setdefault(str(l), {"prises": {}, "choisie": None})
            il["choisie"] = k or None
            d.ecrire_json("index.json", idx)
        return {"bloc": b, "ligne": l, "choisie": k or None, "prises": ks}

    def assembler(self, p):
        d = self.depot
        b = self.p_bloc(p)
        blanc = self.p_reel(p, "blanc", 0.25, 0.0, 5.0)
        blanc_long = self.p_reel(p, "blanc_long", 0.6, 0.0, 10.0)
        with VERROU:
            textes = lignes_du_bloc(d, b)
            disque = d.prises_du_disque(b).get(b, {})
            idx = d.index()
            choix = idx["blocs"].get(b, {}).get("lignes", {})
            morceaux, utilisees, manquantes, sr = [], [], [], None
            pause_avant = False
            for i, t in enumerate(textes, 1):
                muette, pause = analyser_ligne(t)
                if muette:
                    pause_avant = pause_avant or pause
                    continue
                ks = disque.get(i, [])
                if not ks:
                    manquantes.append(i)
                    pause_avant = pause_avant or pause
                    continue
                c = choix.get(str(i), {}).get("choisie")
                k = c if c in ks else ks[-1]
                with open(d.chemin(b, d.nom_prise(b, i, k)), "rb") as f:
                    s, _, brut = lire_wav(f.read())
                if sr is None:
                    sr = s
                elif s != sr:
                    brut = reechantillonner24(brut, s, sr)
                morceaux.append((pause_avant, brut))
                utilisees.append({"ligne": i, "prise": k, "choisie": c == k, "duree": round(len(brut) / 3 / sr, 3)})
                pause_avant = pause
            hors_texte = sorted(l for l in disque if l > len(textes))
            if not morceaux:
                raise Refus(409, f"aucune prise pour le bloc {b}")
            sortie = bytearray()
            for n, (long, brut) in enumerate(morceaux):
                if n:
                    sortie += bytes(3 * int(round((blanc_long if long else blanc) * sr)))
                sortie += brut
            fichier = d.chemin(f"{b}_moi.wav")
            try:
                ecrire_wav(fichier, sr, bytes(sortie))
            except PermissionError:
                raise Refus(409, f"{b}_moi.wav est ouvert dans un autre logiciel : ferme-le, puis recommence")
            duree = round(len(sortie) / 3 / sr, 3)
            res = {"bloc": b, "fichier": os.path.basename(fichier), "duree": duree, "frequence": sr,
                   "lignes": utilisees, "manquantes": manquantes, "hors_texte": hors_texte,
                   "blanc": blanc, "blanc_long": blanc_long, "date": maintenant()}
            idx["blocs"].setdefault(b, {})["assemblage"] = res
            d.ecrire_json("index.json", idx)
        self.log_message("assemblage %s : %.2f s, %d lignes, manquantes %s", b, duree, len(utilisees), manquantes)
        return res

    def modifier(self, p):
        d = self.depot
        b, l = self.p_bloc(p), self.p_entier(p, "ligne", 1, 999)
        corps = self.lire_corps()
        if len(corps) > MAX_TEXTE * 4:
            raise Refus(413, "texte trop long")
        try:
            nouveau = corps.decode("utf-8")
        except UnicodeDecodeError:
            raise Refus(400, "texte non UTF-8")
        nouveau = re.sub(r"[\x00-\x1f\x7f]+", " ", nouveau).strip()
        if len(nouveau) > MAX_TEXTE:
            raise Refus(413, "texte trop long")
        blocs = lire_texte()
        if b not in blocs or not 1 <= l <= len(blocs[b]["lignes"]):
            raise Refus(404, f"ligne inconnue : {b} ligne {l}")
        origine = blocs[b]["lignes"][l - 1]
        retablir = p.get("retablir") == "1" or nouveau == "" or nouveau == origine
        with VERROU:
            mods = d.modifications()
            mb = mods["blocs"].setdefault(b, {})
            m = mb.get(str(l))
            if m is None or m.get("origine") != origine:
                m = {"bloc": b, "ligne": l, "origine": origine, "texte": None, "historique": []}
            m["historique"].append({"texte": None if retablir else nouveau, "date": maintenant()})
            m["texte"] = None if retablir else nouveau
            m["date"] = maintenant()
            mb[str(l)] = m
            d.ecrire_json("modifications.json", mods)
        self.log_message("modification %s ligne %d : %s", b, l, "texte d'origine" if retablir else nouveau[:60])
        return m


def main():
    ap = argparse.ArgumentParser(description="Serveur local du prompteur (prises de voix ligne par ligne).")
    ap.add_argument("--lecture", default="", help="texte de lecture (videos/<vidéo>/script/lecture_*.md) ; défaut : le dernier "
                    "choisi dans la page, sinon les actes 0 et 1")
    ap.add_argument("--racine", default="", help="dossier des prises (défaut : celui du texte, voir textes.json)")
    ap.add_argument("--port", type=int, default=8778)
    a = ap.parse_args()
    for flux in ("stdout", "stderr"):
        f = getattr(sys, flux)
        if f is None:
            setattr(sys, flux, open(os.devnull, "w"))
        else:
            try:
                f.reconfigure(errors="replace")
            except Exception:
                pass
    global INSTANTANE
    INSTANTANE = os.path.join(tempfile.gettempdir(), f"prompteur_texte_{a.port}.json")
    etat, retenir = lire_etat(), False
    if a.lecture:
        chemin, racine, retenir = os.path.abspath(a.lecture), a.racine, True
    elif a.racine:
        chemin, racine = LECTURE_DEFAUT, a.racine          # comme avant : les actes 0 et 1, dans ce dossier
    elif etat and os.path.isfile(str(etat.get("lecture", ""))):
        chemin, racine = etat["lecture"], etat.get("racine") or ""
    else:
        chemin, racine = LECTURE_DEFAUT, ""
    racine = os.path.abspath(racine) if racine else racine_de(chemin)
    try:
        installer_texte(chemin, racine, charger_texte(chemin))
    except Refus as e:
        print(f"[serveur] {e.message}", file=sys.stderr)
        if os.path.realpath(chemin) == os.path.realpath(LECTURE_DEFAUT) or a.lecture:
            sys.exit(1)
        chemin, racine = LECTURE_DEFAUT, racine_de(LECTURE_DEFAUT)   # le dernier texte choisi a disparu
        installer_texte(chemin, racine, charger_texte(chemin))
    if retenir:
        sauver_etat()
    Prompteur.depot = Depot(TEXTE["racine"])
    Prompteur.port = a.port
    python, origine = python_numpy()
    script = CONTROLE if os.path.isfile(CONTROLE) else None
    Prompteur.qualite = Qualite(Prompteur.depot, python, script)

    class Serveur(http.server.ThreadingHTTPServer):
        allow_reuse_address = False   # sous Windows, True laisserait deux serveurs écouter le même port
        daemon_threads = True

    try:
        srv = Serveur(("127.0.0.1", a.port), Prompteur)
    except OSError as e:
        print(f"[serveur] le port {a.port} est déjà pris ({e}). Un prompteur tourne sans doute déjà.", file=sys.stderr)
        sys.exit(1)
    print(f"Prompteur : http://127.0.0.1:{a.port}/prompteur.html")
    print(f"Texte : {TEXTE['lecture']} ({len(TEXTE['donnees']['blocs'])} blocs) ; la page peut en changer (liste « Texte »)")
    print(f"Prises dans : {Prompteur.depot.racine}")
    if Prompteur.qualite.active:
        print(f"Contrôle des prises : chaque nouvelle prise est analysée en arrière-plan ({origine}).")
    else:
        pourquoi = origine if not python else f"controle_voix.py introuvable ({CONTROLE})"
        print(f"[serveur] Contrôle des prises désactivé : {pourquoi}. Le prompteur marche comme avant, "
              "sans nouveaux drapeaux de qualité.", file=sys.stderr)
    print("Ferme cette fenêtre (ou Ctrl+C) pour arrêter le serveur.")
    sys.stdout.flush()
    Prompteur.qualite.demarrer()
    if os.path.isfile(Prompteur.depot.chemin("index.json")):
        Prompteur.qualite.ajouter(None)   # les prises enregistrées sans analyse (serveur arrêté, ancien serveur)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
