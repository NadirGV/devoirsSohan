"""E-mail « Leçons à venir » : toutes les leçons et devoirs à venir, classés par matière,
avec les documents joints. Envoyé seulement quand de nouvelles leçons apparaissent
(ou qu'une consigne change), pour que l'enceinte Google Home lise toujours le dernier e-mail.

Secrets GitHub utilisés :
  MAIL_USER      adresse Gmail qui envoie (ex. le compte de Nadir)
  MAIL_PASSWORD  mot de passe d'application Google de ce compte (16 lettres)
  MAIL_TO_SOHAN  adresse Gmail de Sohan (celle reliée à l'enceinte par Voice Match)
"""
import datetime as dt
import hashlib
import json
import os
import smtplib
import urllib.error
import urllib.request
from email.message import EmailMessage
from email.utils import formataddr

JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]
MAX_PJ = 18 * 1024 * 1024   # Gmail refuse au-delà de 25 Mo (encodage compris)
SUJET = "Leçons à venir"


def _date_fr(s):
    d = dt.date.fromisoformat(s)
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]}"


def _coupe(t, n):
    t = (t or "").strip()
    return t if len(t) <= n else t[:n].rstrip() + " […]"


def _cle(h):
    noms = "|".join(sorted(p.get("nom", "") for p in h.get("pj") or []))
    return hashlib.sha1(f"{h['date']}|{h['matiere']}|{h['texte']}|{noms}".encode()).hexdigest()[:16]


def _etat_precedent(slug, nom):
    """Clés déjà envoyées, lues sur la page publiée. set() si aucune ; None si inconnu."""
    base = os.environ.get("PAGES_URL", "").strip()
    if not base and "/" in os.environ.get("GITHUB_REPOSITORY", ""):
        owner, repo = os.environ["GITHUB_REPOSITORY"].split("/", 1)
        base = f"https://{owner.lower()}.github.io/{repo}"
    if not base:
        return None
    url = f"{base.rstrip('/')}/{slug}/tuteur/{nom}?t={int(dt.datetime.now().timestamp())}"
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            return set(json.load(r).get("cles", []))
    except urllib.error.HTTPError as err:
        return set() if err.code == 404 else None
    except Exception:
        return None


def _ecrire_etat(dossier, nom, cles):
    os.makedirs(dossier, exist_ok=True)
    with open(os.path.join(dossier, nom), "w", encoding="utf-8") as f:
        json.dump({"cles": sorted(cles)}, f)


def _message(data, eleve, a_venir, nouveaux, dossier_slug):
    today = data["maj"][:10]
    ds = [t for t in data.get("ds", []) if t["date"] >= today]
    # Matières dans l'ordre de la prochaine échéance
    ordre = {}
    for x in sorted(a_venir + ds, key=lambda x: x["date"]):
        ordre.setdefault(x["matiere"], x["date"])
    lignes = [f"Bonjour {eleve},", "",
              "Voici toutes tes leçons et tous tes devoirs à venir, classés par matière.",
              "Ce qui est nouveau depuis le dernier e-mail est marqué NOUVEAU.", ""]
    fichiers, vus = [], set()

    def joindre(pj, matiere):
        chemin = os.path.join(dossier_slug, pj.get("fichier", ""))
        if pj.get("type") == "fichier" and pj.get("fichier") and chemin not in vus and os.path.exists(chemin):
            vus.add(chemin)
            fichiers.append((chemin, f"{matiere} - {pj['nom']}"))

    for matiere in ordre:
        lignes += ["", f"===== {matiere.upper()} =====", ""]
        for h in [h for h in a_venir if h["matiere"] == matiere]:
            marque = "  [NOUVEAU]" if _cle(h) in nouveaux else ""
            lignes.append(f"Pour {_date_fr(h['date'])} : {h['texte'] or '(pas de consigne)'}{marque}")
            for p in h.get("pj") or []:
                if p.get("type") == "lien":
                    lignes.append(f"  Lien : {p.get('nom') or p['url']} – {p['url']}")
                elif p.get("type") == "fichier":
                    lignes.append(f"  Document joint : {p['nom']}")
                    if p.get("texte"):
                        lignes.append("  Contenu du document :\n" + _coupe(p["texte"], 3000))
                    joindre(p, matiere)
        for t in [t for t in ds if t["matiere"] == matiere]:
            lignes.append(f"CONTRÔLE le {_date_fr(t['date'])}" + (f" : {t['texte']}" if t.get("texte") else ""))
        cours = [c for c in data.get("cahier", []) if c["matiere"] == matiere][:5]
        if cours:
            lignes += ["", "Ce qu'on a vu en cours récemment :"]
            for c in cours:
                lignes.append(f"- {_date_fr(c['date'])}" + (f" — {c['titre']}" if c.get("titre") else "")
                              + (f" : {_coupe(c['texte'], 1500)}" if c.get("texte") else ""))
                for p in c.get("pj") or []:
                    if p.get("type") == "fichier":
                        if p.get("texte"):
                            lignes.append(f"  Document « {p['nom']} » :\n" + _coupe(p["texte"], 2000))
                        joindre(p, matiere)

    msg = EmailMessage()
    msg["Subject"] = f"{SUJET} – {eleve} – mis à jour le {_date_fr(today)}"
    msg.set_content("\n".join(lignes) + "\n")
    total, ignores = 0, []
    for chemin, nom in fichiers:
        taille = os.path.getsize(chemin)
        if total + taille > MAX_PJ:
            ignores.append(nom)
            continue
        total += taille
        with open(chemin, "rb") as f:
            ext = os.path.splitext(chemin)[1].lower()
            sous = {".pdf": ("application", "pdf"), ".jpg": ("image", "jpeg"), ".jpeg": ("image", "jpeg"),
                    ".png": ("image", "png")}.get(ext, ("application", "octet-stream"))
            nom_pj = nom if nom.lower().endswith(ext) else nom + ext
            msg.add_attachment(f.read(), maintype=sous[0], subtype=sous[1], filename=nom_pj)
    if ignores:
        print("E-mail : pièces jointes trop lourdes, non jointes :", ", ".join(ignores))
    return msg


def envoyer(data, dossier_slug, eleve, destinataire, demo=False):
    today = data["maj"][:10]
    a_venir = sorted([h for h in data["devoirs"] if h["date"] >= today], key=lambda h: h["date"])
    cles = {_cle(h) for h in a_venir}
    nom_etat = f"mail-{eleve.lower()}.json"
    dossier_etat = os.path.join(dossier_slug, "tuteur")
    precedent = set() if demo else _etat_precedent(os.path.basename(dossier_slug.rstrip("/")), nom_etat)
    if precedent is None:
        # Impossible de savoir ce qui a déjà été envoyé : on n'envoie rien plutôt que de risquer
        # un e-mail à chaque passage.
        print("E-mail : état précédent illisible, envoi sauté.")
        _ecrire_etat(dossier_etat, nom_etat, cles)
        return
    nouveaux = cles - precedent
    if not nouveaux:
        print("E-mail : aucune nouvelle leçon, pas d'envoi.")
        _ecrire_etat(dossier_etat, nom_etat, cles)
        return
    msg = _message(data, eleve, a_venir, nouveaux, dossier_slug)
    user, pwd = os.environ.get("MAIL_USER", "").strip(), os.environ.get("MAIL_PASSWORD", "").replace(" ", "")
    if demo:
        with open("/tmp/apercu-mail.eml", "wb") as f:
            f.write(bytes(msg))
        print(f"E-mail (démo) : {len(nouveaux)} nouveauté(s), aperçu dans /tmp/apercu-mail.eml")
        return
    if not (user and pwd and destinataire):
        print("E-mail : secrets MAIL_USER / MAIL_PASSWORD / MAIL_TO_… absents, pas d'envoi.")
        _ecrire_etat(dossier_etat, nom_etat, precedent)  # on enverra dès que ce sera configuré
        return
    msg["From"] = formataddr(("Leçons de " + eleve, user))
    msg["To"] = destinataire
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
            s.login(user, pwd)
            s.send_message(msg)
        print(f"E-mail envoyé à {destinataire} : {len(nouveaux)} nouveauté(s).")
        _ecrire_etat(dossier_etat, nom_etat, cles)
    except Exception as err:
        print("E-mail non envoyé, nouvel essai au prochain passage :", err)
        _ecrire_etat(dossier_etat, nom_etat, precedent)
