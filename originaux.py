# -*- coding: utf-8 -*-
"""Retrouve la prise montée d'origine de chaque ligne d'élan d'un texte de lecture.

Une ligne d'élan (marquée *(élan)* dans le texte de lecture) est une phrase déjà dans la vidéo, relue pour le ton.
Ce module cherche sa prise d'origine dans les dossiers de prises des séances précédentes (son/voix/*/index.json de la
vidéo) : la prise choisie, sinon la dernière, en version nettoyée (<dossier>_propre/<bloc>/<bloc>_lNN.wav) si elle
existe et n'est pas plus vieille que la prise, sinon la prise brute.

Correspondance, sur les mots (minuscules, sans ponctuation, sans notes ni ‖) :
  « exacte »    : la ligne d'élan est une ligne d'origine ;
  « suite »     : elle est la suite de deux ou trois lignes d'un même bloc (fichiers enchaînés par la page) ;
  « coupee »    : elle est un morceau d'une ligne plus longue, coupé dans la prise brute sur les horaires de Whisper
                  (whisper.json du dossier) ; sans eux, « contenue » : la ligne entière ;
  « proche »    : 78 % des mots en commun au moins (un mot changé depuis) ;
  « approchee » : 55 % au moins : la phrase a été réécrite, l'original donne seulement le ton ;
  « seance »    : rien dans les séances passées, mais la ligne a été lue aujourd'hui (variante qui reprend une ligne neuve).
Les dossiers des textes de lecture pas encore archivés (la séance en cours) sont exclus : on veut l'ancienne prise.

Usage : python -I originaux.py <lecture.md> [...]   (rapport, pour vérifier à la main)
"""
import difflib
import glob
import json
import os
import re
import unicodedata

RE_ELAN = re.compile(r"^\s*\*\(élan\)\*\s*")
RE_NOTE = re.compile(r"\*\([^)]*\)\*")


def est_elan(ligne):
    return bool(RE_ELAN.match(ligne))


def sans_elan(ligne):
    return RE_ELAN.sub("", ligne)


def mots(texte):
    t = RE_NOTE.sub(" ", sans_elan(texte))
    t = unicodedata.normalize("NFKC", t).lower()
    t = t.replace("‑", "-").replace("’", "'").replace("’", "'")
    t = re.sub(r"[*‖/«»“”\"…:;,.!?()\[\]–—]", " ", t)
    t = t.replace("-", " ").replace("'", " ")
    return [m for m in t.split() if m]


class Prise:
    __slots__ = ("dossier", "rep", "bloc", "ligne", "k", "texte", "date", "fichier", "propre")

    def __init__(self, **k):
        for a, v in k.items():
            setattr(self, a, v)


def _prises_du_dossier(rep):
    """les prises qui servent (choisie, sinon la dernière) d'un dossier de prises, chemin complet"""
    dossier = os.path.basename(os.path.normpath(rep))
    try:
        with open(os.path.join(rep, "index.json"), encoding="utf-8") as f:
            idx = json.load(f)
    except (OSError, ValueError):
        return []
    out = []
    for bloc, b in (idx.get("blocs") or {}).items():
        for nl, l in (b.get("lignes") or {}).items():
            prises = l.get("prises") or {}
            if not prises:
                continue
            k = l.get("choisie") or max(int(x) for x in prises)
            p = prises.get(str(k))
            if not p or est_elan(p.get("texte", "")):    # une relecture d'élan n'est jamais l'original
                continue
            nn = int(nl)
            brut = os.path.join(rep, bloc, f"{bloc}_l{nn:02d}_p{k}.wav")
            if not os.path.isfile(brut):
                continue
            propre = os.path.join(os.path.normpath(rep) + "_propre", bloc, f"{bloc}_l{nn:02d}.wav")
            ok_propre = os.path.isfile(propre) and os.path.getmtime(propre) >= os.path.getmtime(brut) - 1
            out.append(Prise(dossier=dossier, rep=rep, bloc=bloc, ligne=nn, k=int(k), texte=p.get("texte", ""),
                             date=p.get("date", ""), fichier=propre if ok_propre else brut, propre=ok_propre))
    return out


def toutes_les_prises(voix, exclus=()):
    ex = {os.path.normcase(os.path.realpath(e)) for e in exclus}
    out = []
    for f in sorted(glob.glob(os.path.join(voix, "*", "index.json"))):
        d = os.path.dirname(f)
        if os.path.normcase(os.path.realpath(d)) in ex:
            continue
        out += _prises_du_dossier(d)
    return out


def _whisper(rep, cache={}):
    dossier = rep
    if dossier not in cache:
        try:
            with open(os.path.join(rep, "whisper.json"), encoding="utf-8") as f:
                cache[dossier] = json.load(f)
        except (OSError, ValueError):
            cache[dossier] = None
    return cache[dossier]


def _coupe(voix, p, m):
    """(début, fin) en secondes du morceau m dans la prise brute p, par les horaires de mots de Whisper ; None sinon"""
    w = _whisper(p.rep)
    try:
        ws = w["blocs"][p.bloc]["lignes"][str(p.ligne)]["prises"][str(p.k)]["mots"]
    except (TypeError, KeyError):
        return None
    plat, ref = [], []                     # chaque mot normalisé de Whisper, avec l'indice de son mot d'origine
    for i, x in enumerate(ws):
        for mm in mots(x["m"]):
            plat.append(mm); ref.append(i)
    sm = difflib.SequenceMatcher(None, plat, m, autojunk=False)
    blocs = [b for b in sm.get_matching_blocks() if b.size]
    if not blocs or sum(b.size for b in blocs) < 0.7 * len(m):
        return None
    # mots du morceau que Whisper a écrits autrement au bord (« vingt » → « 20. ») : on prend autant de mots en plus
    manque_debut = blocs[0].b
    manque_fin = len(m) - (blocs[-1].b + blocs[-1].size)
    j0 = max(0, blocs[0].a - manque_debut)
    j1 = min(len(plat) - 1, blocs[-1].a + blocs[-1].size - 1 + manque_fin)
    i0, i1 = ref[j0], ref[j1]
    d = ws[i0]["d"]; f = ws[i1]["f"]
    avant = ws[i0 - 1]["f"] if i0 > 0 else max(0.0, d - 0.3)
    apres = ws[i1 + 1]["d"] if i1 + 1 < len(ws) else f + 0.4
    return round(max(avant, d - 0.3, (avant + d) / 2), 3), round(min(apres, f + 0.4, max(f + 0.12, (f + apres) / 2)), 3)


def _sequences(prises):
    """chaque prise seule, puis les suites de 2 ou 3 lignes consécutives d'un même bloc (la plus récente d'abord)"""
    rec = sorted(prises, key=lambda p: p.date, reverse=True)
    out = [[p] for p in rec]
    par_bloc = {}
    for p in rec:
        par_bloc.setdefault((p.dossier, p.bloc), {})[p.ligne] = p
    for lignes in par_bloc.values():
        for n in sorted(lignes):
            seq = [lignes[n]]
            for j in (n + 1, n + 2):
                if j not in lignes:
                    break
                seq = seq + [lignes[j]]
                out.append(seq)
    return out


def chercher(ligne, prises, voix=""):
    """meilleure correspondance d'une ligne d'élan : {mode, morceaux [(fichier, début, fin)], source, texte} ou None"""
    m = mots(ligne)
    if not m:
        return None
    cle = " ".join(m)
    seqs = [(s, [w for q in s for w in mots(q.texte)]) for s in _sequences(prises)]
    for s, sm in seqs:
        if " ".join(sm) == cle:
            return _res("exacte" if len(s) == 1 else "suite", s)
    # morceau d'une ligne plus longue : la ligne où il pèse le plus, coupé sur les horaires de Whisper
    cont = [(len(m) / len(sm), s) for s, sm in seqs if len(s) == 1 and len(m) >= 3 and (" " + cle + " ") in (" " + " ".join(sm) + " ")]
    if cont:
        cont.sort(key=lambda x: -x[0])
        p = cont[0][1][0]
        brut = os.path.join(p.rep, p.bloc, f"{p.bloc}_l{p.ligne:02d}_p{p.k}.wav")
        c = _coupe(voix, p, m) if voix else None
        if c:
            r = _res("coupee", [p]); r["morceaux"] = [(brut, c[0], c[1])]; r["propre"] = False
            return r
        return _res("contenue", [p])
    meilleur, score = None, 0.0
    for s, sm in seqs:
        if not sm:
            continue
        r = difflib.SequenceMatcher(None, m, sm, autojunk=False).ratio()
        if r > score + 1e-9:
            meilleur, score = s, r
    if meilleur and score >= 0.78:
        return _res("proche", meilleur, score)
    if meilleur and score >= 0.55:
        return _res("approchee", meilleur, score)
    return None


def _res(mode, ps, score=1.0):
    return {"mode": mode, "morceaux": [(p.fichier, None, None) for p in ps], "propre": all(p.propre for p in ps),
            "source": " + ".join(f"{p.dossier}/{p.bloc} l{p.ligne:02d} p{p.k}" for p in ps),
            "date": ps[0].date[:10], "texte": " ".join(sans_elan(p.texte) for p in ps), "score": round(score, 3)}


def pour_le_texte(blocs, voix, exclus=()):
    """ajoute à chaque bloc « originaux » : {indice de ligne (0…): résultat} pour ses lignes d'élan.
    D'abord les prises des séances passées ; à défaut, celles de la séance en cours (dossiers exclus), mode « seance ».
    Rend (morceaux servis [(fichier, début, fin)], rapport [(bloc, ligne, texte, résultat ou None)])."""
    prises = toutes_les_prises(voix, exclus)
    seance = [p for d in exclus if os.path.isdir(d) for p in _prises_du_dossier(d)]
    morceaux, rapport = [], []
    for b in blocs:
        b["originaux"] = {}
        for i, l in enumerate(b["lignes"]):
            if not est_elan(l):
                continue
            r = chercher(l, prises, voix)
            if not r or r["mode"] == "approchee":
                r2 = chercher(l, seance, voix)
                if r2 and r2["mode"] in ("exacte", "suite", "proche"):
                    r = r2; r["mode"] = "seance"
            rapport.append((b["id"], i + 1, sans_elan(l), r))
            if r:
                ids = []
                for mc in r["morceaux"]:
                    mc = tuple(mc)
                    if mc not in morceaux:
                        morceaux.append(mc)
                    ids.append(morceaux.index(mc))
                b["originaux"][str(i)] = {"ids": ids, "mode": r["mode"], "source": r["source"], "date": r["date"],
                                          "propre": r["propre"], "texte": r["texte"]}
    return morceaux, rapport


if __name__ == "__main__":
    import importlib.util
    import sys
    ici = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("prep", os.path.join(ici, "prepare.py"))
    prep = importlib.util.module_from_spec(spec); spec.loader.exec_module(prep)
    total = trouves = 0
    for chemin in sys.argv[1:]:
        video = os.path.dirname(os.path.dirname(os.path.abspath(chemin)))
        voix = os.path.join(video, "son", "voix")
        exclus = [os.path.join(voix, d) for d in ("v4_fin", "v4_inserts", "v4_inserts2", "v4_secours")]
        _, rap = pour_le_texte(prep.lire(chemin), voix, exclus)
        print(f"== {os.path.basename(chemin)}")
        for b, n, t, r in rap:
            total += 1; trouves += bool(r)
            print(f"  {b} l{n:02d} {'—' if not r else r['mode']:9} {r['source'] if r else ''}{'' if not r or r['propre'] else ' (brute)'}\n      {t[:90]}")
            if r and r["mode"] == "coupee":
                print(f"      coupe : {r['morceaux'][0][1]} → {r['morceaux'][0][2]} s")
            if r and r["mode"] != "exacte":
                print(f"      original : {r['texte'][:110]}")
    print(f"{trouves}/{total} lignes d'élan avec leur original")
