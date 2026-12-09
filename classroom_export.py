"""Export des documents Classroom de Sohan pour le projet leconsGemini.

Le script Classroom (Apps Script) range les documents sur Koofr :
    /Classroom/<Matière>/<Thème>/<document>
(le sous-dossier « Pronote » de chaque matière est ignoré ici : ces documents sont déjà exportés
avec les devoirs). Pour chaque matière qui a un devoir ou un contrôle à venir, on prend les
documents les plus récents, on en extrait le texte et on publie une copie à côté de la page Kindle,
pour que l'e-mail « Leçons à venir » et le tuteur puissent s'en servir.

Variables d'environnement : KOOFR_USER, KOOFR_PASS.
"""
import email.utils
import hashlib
import os
import re
import subprocess
import tempfile
import urllib.parse
import xml.etree.ElementTree as ET

import requests

import koofr_pronote

RACINE = "/Classroom"
DOCS_PAR_MATIERE = 4
TAILLE_MAX = 15 * 1024 * 1024
MAX_TEXTE = 8000
TEXTE = {"pdf", "txt", "html", "htm", "md", "csv"}
OFFICE = {"doc", "docx", "odt", "rtf", "ppt", "pptx", "odp", "pps", "ppsx", "xls", "xlsx", "ods"}
NS = {"d": "DAV:"}


def _lister(session, chemin):
    """Contenu direct d'un dossier Koofr : [(nom, est_dossier, horodatage)]."""
    r = session.request("PROPFIND", koofr_pronote.DAV + urllib.parse.quote(chemin.rstrip("/") + "/"),
                        headers={"Depth": "1"}, timeout=60)
    if r.status_code == 401:
        raise RuntimeError("Koofr refuse l'identifiant ou le mot de passe d'application")
    if r.status_code >= 300:
        return []
    out, soi = [], urllib.parse.unquote(urllib.parse.urlparse(koofr_pronote.DAV).path) + chemin.rstrip("/")
    for rep in ET.fromstring(r.content).findall("d:response", NS):
        href = urllib.parse.unquote(urllib.parse.urlparse(rep.findtext("d:href", "", NS)).path).rstrip("/")
        if href == soi.rstrip("/"):
            continue
        prop = rep.find("d:propstat/d:prop", NS)
        dossier = prop is not None and prop.find("d:resourcetype/d:collection", NS) is not None
        quand = 0.0
        if prop is not None and prop.findtext("d:getlastmodified", None, NS):
            try:
                quand = email.utils.parsedate_to_datetime(prop.findtext("d:getlastmodified", "", NS)).timestamp()
            except (TypeError, ValueError):
                pass
        out.append((href.rsplit("/", 1)[-1], dossier, quand))
    return out


def _texte(nom, data, vers_pdf):
    ext = os.path.splitext(nom)[1].lower().lstrip(".")
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "doc." + (ext or "bin"))
        with open(src, "wb") as f:
            f.write(data)
        if ext in ("txt", "md", "csv"):
            texte = data.decode("utf-8", errors="ignore")
        elif ext in ("html", "htm"):
            texte = re.sub(r"<[^>]+>", " ", data.decode("utf-8", errors="ignore"))
        else:
            pdf = src if ext == "pdf" else (vers_pdf(src, tmp) if ext in OFFICE else None)
            if not pdf:
                return ""
            texte = subprocess.run(["pdftotext", "-l", "15", pdf, "-"], capture_output=True,
                                   text=True, timeout=120).stdout
    texte = re.sub(r"[ \t]+", " ", texte)
    return re.sub(r"\n\s*\n+", "\n\n", texte).strip()[:MAX_TEXTE]


def exporter(matieres_pronote, dossier_slug, vers_pdf, session=None):
    """Renvoie la liste des documents Classroom récents des matières données (noms Pronote)."""
    if session is None:
        user, mdp = os.environ.get("KOOFR_USER"), os.environ.get("KOOFR_PASS")
        if not (user and mdp):
            print("Classroom : KOOFR_USER / KOOFR_PASS absents, documents non exportés.")
            return []
        session = requests.Session()
        session.auth = (user, mdp)
    existants = {nom: (dossier, q) for nom, dossier, q in _lister(session, RACINE)}
    resultat = []
    for mat_pronote in sorted(set(matieres_pronote)):
        dossier_mat = koofr_pronote.matiere(mat_pronote)
        if dossier_mat not in existants:
            continue
        fichiers = []   # (horodatage, chemin, thème, nom)

        def parcourir(chemin, theme, profondeur):
            for nom, est_dossier, quand in _lister(session, chemin):
                if est_dossier:
                    if nom != "Pronote" and profondeur < 3:
                        parcourir(f"{chemin}/{nom}", theme or nom, profondeur + 1)
                elif os.path.splitext(nom)[1].lower().lstrip(".") in TEXTE | OFFICE:
                    fichiers.append((quand, f"{chemin}/{nom}", theme or "", nom))

        parcourir(f"{RACINE}/{dossier_mat}", "", 0)
        for quand, chemin, theme, nom in sorted(fichiers, reverse=True)[:DOCS_PAR_MATIERE]:
            try:
                r = session.get(koofr_pronote.DAV + urllib.parse.quote(chemin), timeout=120)
                if r.status_code >= 300 or len(r.content) > TAILLE_MAX:
                    continue
                h = hashlib.sha1(r.content).hexdigest()[:12]
                propre = re.sub(r"[^\w.\-]+", "_", nom) or "document"
                rel = f"docs/classroom/{h}/{propre}"
                os.makedirs(os.path.join(dossier_slug, os.path.dirname(rel)), exist_ok=True)
                with open(os.path.join(dossier_slug, rel), "wb") as f:
                    f.write(r.content)
                resultat.append({"matiere": mat_pronote, "theme": theme, "nom": nom, "quand": quand,
                                 "texte": _texte(nom, r.content, vers_pdf), "fichier": rel})
            except Exception as err:
                print("Classroom : document ignoré :", chemin, err)
    print(f"Classroom : {len(resultat)} document(s) exporté(s).")
    return resultat
