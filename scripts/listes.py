#!/usr/bin/env python3
"""Lire et écrire les listes en CSV, et montrer sans risque un texte venu du web.

Un CSV s'ouvre dans Excel, qui exécute comme une formule toute case commençant par = + - ou @. Ces cases reçoivent une
apostrophe à l'écriture, retirée à la lecture. Un téléphone écrit avec des espaces (« +32 81 … ») n'est jamais une
formule : il reste tel quel.
"""
import csv, io, re, unicodedata

_FORMULE = re.compile(r"'*\s*[=+\-@]|'*[\t\r]")
_TELEPHONE = re.compile(r"\+\d+(?: \d+)+")


def _proteger(valeur):
    v = str("" if valeur is None else valeur).replace("\0", "")
    return "'" + v if _FORMULE.match(v) and not _TELEPHONE.fullmatch(v) else v


def _rendre(v):
    v = v or ""
    return v[1:] if v.startswith("'") and _FORMULE.match(v) else v


def charger(chemin):
    """Les lignes d'une liste, un dict de textes chacune."""
    try:
        with open(chemin, "rb") as f:
            octets = f.read()
        try:
            texte = octets.decode("utf-8-sig")
        except UnicodeDecodeError:
            texte = octets.decode("cp1252")  # un Excel qui réenregistre en « CSV » tout court
        entete = texte.split("\n", 1)[0]
        lecteur = csv.DictReader(io.StringIO(texte, newline=""), delimiter="," if entete.count(",") > entete.count(";") else ";")
        return [{k: _rendre(v) for k, v in ligne.items() if k is not None} for ligne in lecteur]
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise ValueError(f"Impossible de lire {chemin} : {getattr(e, 'strerror', None) or 'ce n’est pas un CSV lisible'}.") from None


def ecrire(chemin, lignes, colonnes):
    """Écrit la liste pour un Excel en français : « ; » et UTF-8 avec marque."""
    tampon = io.StringIO(newline="")
    sortie = csv.writer(tampon, delimiter=";")
    sortie.writerow(colonnes)
    sortie.writerows([_proteger(ligne.get(c)) for c in colonnes] for ligne in lignes)
    octets = tampon.getvalue().encode("utf-8-sig", "replace")  # tout est prêt avant de toucher au fichier
    with open(chemin, "wb") as f:
        f.write(octets)


def montrer(texte, largeur):
    """Le texte sur une ligne, sans caractère de contrôle ni de sens d'écriture, coupé à largeur."""
    propre = "".join(" " if c.isspace() or unicodedata.category(c) in ("Cc", "Zl", "Zp") else "" if unicodedata.category(c)[0] == "C" else c
                     for c in str(texte or ""))
    propre = " ".join(propre.split())
    return propre if len(propre) <= largeur else propre[:max(0, largeur - 1)].rstrip() + "…"
