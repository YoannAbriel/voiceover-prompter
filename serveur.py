# -*- coding: utf-8 -*-
"""Serveur local du prompteur : sert la page et garde les prises de voix, ligne par ligne.

Usage : python -I pipeline/son/prompteur/serveur.py [--racine DOSSIER] [--port 8778]

Bibliothèque standard seulement. Écoute seulement sur 127.0.0.1.

Points d'accès :
  GET  /prises                              index JSON des prises, choix, assemblages et modifications
  GET  /prise?bloc=a1-03&ligne=3&k=2        une prise (WAV), pour la réécouter
  GET  /assemblage?bloc=a1-03               le bloc assemblé (WAV)
  POST /prise?bloc=a1-03&ligne=3            corps = WAV mono 24 bits ; écrit <racine>/<bloc>/<bloc>_l03_p<k>.wav
       en-têtes facultatifs (encodés en URL) : X-Texte (texte lu), X-Transcription (ce que Vosk a entendu),
       X-Mode (« suivi » ou « libre »), X-Methode (comment la coupe a été trouvée)
  POST /choisir?bloc=…&ligne=…&prise=…      prise=0 : revenir à « la dernière »
  POST /assembler?bloc=…[&blanc=0.25&blanc_long=0.6]
                                            écrit <racine>/<bloc>_moi.wav (prises choisies, sinon les dernières)
  POST /modifier?bloc=…&ligne=…             corps = nouveau texte (UTF-8) ; corps vide ou &retablir=1 : texte d'origine
Tout le reste est servi depuis le dossier du prompteur (fichiers seulement, pas de liste de dossier).
"""
import argparse
import datetime
import http.server
import io
import json
import os
import re
import sys
import threading
import urllib.parse
import wave

ICI = os.path.dirname(os.path.abspath(__file__))
STUDIO = os.path.dirname(os.path.dirname(os.path.dirname(ICI)))
RACINE_DEFAUT = os.path.join(STUDIO, "videos", "01-ai2040-plan-a", "son", "voix", "moi")
TEXTE_JS = os.path.join(ICI, "texte.js")

MAX_ENVOI = 20 * 1024 * 1024          # 20 Mo par envoi
MAX_TEXTE = 4000                      # caractères d'une ligne réécrite
MAX_DUREE_PRISE = 120.0               # secondes
RE_BLOC = re.compile(r"[a-z]{1,3}[0-9]?-[0-9]{2}[a-z]?")
RE_ENTIER = re.compile(r"[0-9]{1,4}")
RE_NOTE = re.compile(r"\*\([^)]*\)\*|(?<!\*)\*(?!\*)[^*]+(?<!\*)\*(?!\*)")
VERROU = threading.Lock()


def maintenant():
    return datetime.datetime.now().isoformat(timespec="seconds")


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
        os.replace(tmp, p)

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


# ---------------------------------------------------------------- serveur HTTP
class Prompteur(http.server.SimpleHTTPRequestHandler):
    depot = None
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
        return {"racine": d.racine, "blocs": blocs, "modifications": mods["blocs"]}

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
        return {"bloc": b, "ligne": l, "k": k, "fichier": os.path.relpath(fichier, d.racine), **meta}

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
    print("Ferme cette fenêtre (ou Ctrl+C) pour arrêter le serveur.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
