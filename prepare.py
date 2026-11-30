# -*- coding: utf-8 -*-
"""Prépare le texte du prompteur à partir d'un texte de lecture (script/lecture_*.md).

Usage : python -I pipeline/son/prompteur/prepare.py [chemin/lecture.md]
Écrit pipeline/son/prompteur/texte.js (window.PROMPTEUR = {...}).
Le serveur du prompteur n'a plus besoin de ce fichier : il lit lui-même le texte choisi (lire, donnees) et sert /texte.js.
texte.js reste celui des outils lancés à la main (nettoie_voix.py, transcrit_whisper.py…), par défaut les actes 0 et 1.
Chaque bloc porte « acte » : le dernier titre « ## … » qui le précède (« Acte 1 : Le mur », « Test micro »).
"""
import json, os, re, sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(os.path.dirname(ICI))
DEFAUT = os.path.join(os.path.dirname(RACINE), "videos", "01-ai2040-plan-a", "script", "lecture_actes0-1.md")


def lire(chemin):
    t = open(chemin, encoding="utf-8").read().splitlines()
    blocs, b, acte = [], None, ""
    for ligne in t:
        s = ligne.strip()
        m = re.match(r"^###\s+([a-z]{1,3}\d?-\d+[a-z]?)\s*·\s*(.*)$", s)
        mo = re.match(r"^####\s+Optionnel\s*·\s*([a-z]{1,3}-\d+[a-z]?)\s*·\s*(.*)$", s)
        if m or mo:
            g = m or mo
            b = {"id": g.group(1), "titre": g.group(2), "optionnel": bool(mo), "acte": acte,
                 "intention": "", "repere": "", "lignes": [], "apres": ""}
            blocs.append(b)
            continue
        if s.startswith("## "):
            acte = s[3:].strip()               # le groupe des blocs qui suivent (acte, test de micro…)
            if b is not None and not s.startswith("## Acte"):
                b = None
            continue
        if b is None:
            continue
        if s.startswith("**Intention :**") or s.startswith("*Intention :*"):
            txt = re.sub(r"^\**\*?Intention :\**\*?\s*", "", s)
            txt = re.split(r"\*Repère :\*", txt)[0]
            b["intention"] = txt.strip()
        elif s.startswith("**Repère :**"):
            b["repere"] = re.sub(r"^\*\*Repère :\*\*\s*", "", s)
        elif s.startswith(">"):
            txt = s.lstrip(">").strip()
            if txt:
                b["lignes"].append(txt)
        elif s.startswith("*Après le bloc"):
            b["apres"] = s.strip("*")
    return [x for x in blocs if x["lignes"]]


def donnees(src, ident=None):
    """le texte pour la page : {source, lecture (identifiant), blocs}"""
    return {"source": os.path.basename(src), "lecture": ident or os.path.abspath(src).replace("\\", "/"), "blocs": lire(src)}


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else DEFAUT
    data = donnees(src)
    blocs = data["blocs"]
    out = os.path.join(ICI, "texte.js")
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write("window.PROMPTEUR = ")
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write(";\n")
    n = sum(len(b["lignes"]) for b in blocs)
    print(f"{len(blocs)} blocs ({sum(b['optionnel'] for b in blocs)} optionnels), {n} lignes -> {out}")


if __name__ == "__main__":
    main()
