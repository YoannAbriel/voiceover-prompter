# -*- coding: utf-8 -*-
"""Serveur local du prompteur : sert la page et garde les prises de voix, ligne par ligne.

Usage : python -I pipeline/son/prompteur/serveur.py [--racine DOSSIER] [--port 8778]

Bibliothèque standard seulement. Écoute seulement sur 127.0.0.1.

Points d'accès :
  GET  /prises                              index JSON des prises, choix, assemblages et modifications ; aussi
                                            « qualite » (contenu de qualite.json, ou null) et « analyse »
                                            ({active, en_cours, attente : prises « bloc/ligne/k » en file ou en cours})
  GET  /prise?bloc=a1-03&ligne=3&k=2        une prise (WAV), pour la réécouter
  GET  /assemblage?bloc=a1-03               le bloc assemblé (WAV)
  POST /prise?bloc=a1-03&ligne=3            corps = WAV mono 24 bits ; écrit <racine>/<bloc>/<bloc>_l03_p<k>.wav
       en-têtes facultatifs (encodés en URL) : X-Texte (texte lu), X-Transcription (ce que Vosk a entendu),
       X-Mode (« suivi » ou « libre »), X-Methode (comment la coupe a été trouvée)
       puis met l'analyse de la prise en file (voir plus bas) ; la réponse n'attend pas l'analyse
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
import http.server
import io
import json
import os
import re
import struct
import subprocess
import sys
import tarfile
import threading
import time
import urllib.parse
import wave

ICI = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(os.path.dirname(os.path.dirname(ICI)))
RACINE_DEFAUT = os.path.join(STUDIO, "videos", "01-ai2040-plan-a", "son", "voix", "moi")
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
def lire_texte():
    try:
        s = open(TEXTE_JS, encoding="utf-8").read()
        d = json.loads(s[s.index("=") + 1:].strip().rstrip(";"))
        return {b["id"]: b for b in d.get("blocs", [])}
    except (OSError, ValueError) as e:
        raise Refus(500, f"texte.js illisible ({e}) : relance prepare.py")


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
        for essai in (1, 2):
            t0 = time.monotonic()
            try:
                r = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   cwd=os.path.dirname(self.script), timeout=DUREE_MAX_ANALYSE,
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

    def refuser(self, e):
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
                return self.envoyer_fichier(self.depot.chemin(b, self.depot.nom_prise(b, l, k)), "audio/wav")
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
        try:
            self.verifier_origine(True)
            chemin = urllib.parse.urlsplit(self.path).path
            p = self.params()
            if chemin == "/prise":
                return self.envoyer_json(self.nouvelle_prise(p))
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
        return {"racine": d.racine, "blocs": blocs, "modifications": mods["blocs"], "qualite": q, "analyse": analyse}

    def nouvelle_prise(self, p):
        d = self.depot
        b, l = self.p_bloc(p), self.p_entier(p, "ligne", 1, 999)
        ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if ctype not in ("audio/wav", "audio/x-wav", "audio/wave"):
            raise Refus(415, "type attendu : audio/wav")
        corps = self.lire_corps()
        sr, _, brut = lire_wav(corps)
        duree = round(len(brut) / 3 / sr, 3)
        meta = {
            "duree": duree,
            "frequence": sr,
            "texte": self.entete_texte("X-Texte"),
            "transcription": self.entete_texte("X-Transcription"),
            "libre": self.entete_texte("X-Mode", 20) == "libre",
            "methode": self.entete_texte("X-Methode", 60),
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
        self.log_message("prise %s ligne %d p%d (%.2f s%s)", b, l, k, duree, ", libre" if meta["libre"] else "")
        if self.qualite:
            self.qualite.ajouter(f"{b}/{l}/{k}")   # analysée par le fil de travail, sans attendre ici
        return {"bloc": b, "ligne": l, "k": k, "fichier": os.path.relpath(fichier, d.racine), **meta}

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
    ap.add_argument("--racine", default=RACINE_DEFAUT, help="dossier des prises (défaut : %(default)s)")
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
    Prompteur.depot = Depot(a.racine)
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
