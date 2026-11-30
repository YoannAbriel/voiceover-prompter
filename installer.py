# -*- coding: utf-8 -*-
"""Installe ce qui n'est pas dans le dépôt : la bibliothèque Vosk pour le navigateur et le modèle français.

Usage : python -I installer.py
- lib/vosk.js : vosk-browser 0.0.8 depuis jsDelivr (environ 5,8 Mo)
- modele/vosk-model-small-fr-0.22.tar.gz : modèle français léger d'alphacephei (environ 42 Mo),
  reconditionné en tar.gz AVEC les entrées de dossiers (sinon le navigateur échoue : « Failed to sync file system »).
Ce sont des téléchargements : à lancer avec l'accord de l'utilisateur.
"""
import io, os, sys, tarfile, tempfile, time, urllib.request, zipfile

ICI = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "studio-prompteur/1.0"}
LIB_URL = "https://cdn.jsdelivr.net/npm/vosk-browser@0.0.8/dist/vosk.js"
MODELE_URL = "https://alphacephei.com/vosk/models/vosk-model-small-fr-0.22.zip"


def telecharger(url, dest):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=600) as r, open(dest, "wb") as f:
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b)
    return os.path.getsize(dest)


def main():
    os.makedirs(os.path.join(ICI, "lib"), exist_ok=True)
    os.makedirs(os.path.join(ICI, "modele"), exist_ok=True)
    lib = os.path.join(ICI, "lib", "vosk.js")
    if not os.path.exists(lib):
        print("vosk.js :", telecharger(LIB_URL, lib), "octets")
    cible = os.path.join(ICI, "modele", "vosk-model-small-fr-0.22.tar.gz")
    if not os.path.exists(cible):
        with tempfile.TemporaryDirectory() as tmp:
            zp = os.path.join(tmp, "modele.zip")
            print("modèle (zip) :", telecharger(MODELE_URL, zp), "octets")
            z = zipfile.ZipFile(zp)
            assert all(not n.startswith("/") and ".." not in n.split("/") for n in z.namelist()), "chemin suspect dans l'archive"
            now = int(time.time())
            with tarfile.open(cible, "w:gz", format=tarfile.USTAR_FORMAT) as t:
                for info in z.infolist():
                    name = info.filename.rstrip("/")
                    ti = tarfile.TarInfo(name); ti.mtime = now
                    if info.is_dir():
                        ti.type = tarfile.DIRTYPE; ti.mode = 0o755; t.addfile(ti)
                    else:
                        data = z.read(info.filename); ti.size = len(data); ti.mode = 0o644
                        t.addfile(ti, io.BytesIO(data))
        print("modèle (tar.gz) :", os.path.getsize(cible), "octets")
    print("prêt")


if __name__ == "__main__":
    sys.exit(main())
