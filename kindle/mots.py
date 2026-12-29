"""Prépare kindle/mots-anglais.json (lu par la Kindle) à partir des mots exportés de la page.

Usage : python kindle/mots.py DOSSIER   (un fichier JSON par mot, exporté de la base de la page)
N'écrit rien si aucun mot n'est trouvé, pour ne jamais vider la liste par erreur.
"""
import json
import pathlib
import sys

SORTIE = pathlib.Path(__file__).with_name("mots-anglais.json")


def lire(dossier):
    mots = []
    for f in pathlib.Path(dossier).rglob("*.json"):
        d = json.loads(f.read_text(encoding="utf-8"))
        d = d.get("data", d) if isinstance(d, dict) else {}
        if not isinstance(d, dict) or d.get("etat") != "box" or not d.get("mot") or not d.get("sens"):
            continue
        verso = str(d["sens"]) + (f" ({d['anglais']})" if d.get("anglais") else "")
        mots.append((str(d.get("ajoute", "")), str(d["mot"])[:200], verso[:400]))
    return [{"front": m, "back": v} for _, m, v in sorted(mots)]


if __name__ == "__main__":
    mots = lire(sys.argv[1])
    if not mots:
        sys.exit("Aucun mot trouvé : fichier laissé tel quel.")
    texte = json.dumps({"mots": mots}, ensure_ascii=False, indent=1) + "\n"
    if SORTIE.exists() and SORTIE.read_text(encoding="utf-8") == texte:
        print(f"Inchangé : {len(mots)} mots")
    else:
        SORTIE.write_text(texte, encoding="utf-8")
        print(f"Mis à jour : {len(mots)} mots")
