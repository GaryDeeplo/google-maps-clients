#!/usr/bin/env python3
"""Qui contacter en premier, pour quel service, pourquoi, et avec quel message.

    python scripts/score.py output/<dossier>/<liste>.csv --cible <id>    renote une liste sans refaire la recherche

scripts/scrape.py appelle appliquer(rows, …) une fois les sites lus. Les règles viennent du profil validé
(profil.json) et de scripts/signes.json. Aucun modèle de langage ici : les phrases sont écrites d'avance,
et seuls le nom de l'entreprise et des chiffres viennent de la fiche, donc rien de ce qui est écrit sur un
site ne peut se glisser dans un message.
"""
import argparse, collections, math, os, re, sys, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import profil, solutions  # noqa: E402

FIELDS = ["priorite", "score", "service", "raison", "contact_email", "type_email", "objet", "message", "message_court",
          "autre_service", "potentiel", "besoin"]
HORS, AUTRE_METIER = "hors cible", "autre métier que la cible"
CONTROLE = " (à vérifier avant d'écrire)"
SEUILS = {"P1": 65, "P2": 50}
# Potentiel, sur 100 : l'affluence compte pour moitié, le reste dit que l'entreprise investit déjà.
AVIS, NOTE, SITE, PUB, OUTILS = (10, 25, 38, 50), 10, 10, 15, (0, 8, 15)
AUTRE_SERVICE, SANS_ANGLE, ILLISIBLE = 5, 15, 40
METIER = ("ecommerce_paiement", "reservation", "commande_livraison", "crm_marketing", "logiciel_metier")
PAYANTS = METIER + ("chat", "assistant_ia")
ADRESSES = 3  # autant de fiches sur un même site : la décision se prend ailleurs
IMPERSONNELLE, A_VERIFIER = "impersonnelle", "nominative ou à vérifier"
_GENERIQUE = re.compile(r"(?:info|infos|information|contact|contacts|contactez|hello|bonjour|hallo|mail|email|office|bureau|accueil|reception|"
                        r"secretariat|admin|administration|direction|commercial|vente|ventes|sales|shop|boutique|magasin|client|clients|"
                        r"service|services|serviceclient|support|sav|reservation|reservations|resa|booking|bookings|rdv|rendezvous|"
                        r"restaurant|resto|hotel|salon|cabinet|agence|atelier|garage|team|equipe|welcome|devis|commande|commandes|compta)")


STOP = "a demandé à ne plus être contacté"


def _n(v):
    try:
        return float(str(v or 0).replace(",", "."))
    except ValueError:
        return 0.0


def _avis(row):
    return int(_n(row.get("review_count")))


def _nb(row):
    return f"{_avis(row):,}".replace(",", "\u00a0")  # « 2 519 », sans coupure de ligne


def _note(row):
    return f"{_n(row.get('review_rating')):.1f}".replace(".", ",")


def _outils(row, colonnes):
    return [t for c in colonnes for t in (row.get(c) or "").split(", ") if t and t != solutions.NONE]


def _vrais(row, colonnes):
    """_outils sans les entrées qui disent seulement « il y a une page de réservation »."""
    return [t for t in _outils(row, colonnes) if t not in solutions.NOT_TOOLS]


def _vu(row, terme):
    """Les outils de la ligne que désigne un terme : @groupe, catégorie ou nom d'outil."""
    if terme.startswith("@"):
        groupe = profil.signes()["groupes"][terme[1:]]
        return [t for t in _outils(row, solutions.categories()) if t in groupe]
    if terme in solutions.categories():
        return _outils(row, [terme])
    return [t for t in _outils(row, solutions.categories()) if t.lower() == terme.lower()]


def paliers(rows):
    """Les quartiles d'avis de la liste : « beaucoup d'avis » ne veut pas dire la même chose pour un
    restaurant et pour un comptable. Sous 8 entreprises, des seuils fixes."""
    n = sorted(filter(None, map(_avis, rows)))
    return [n[len(n) * q // 4] for q in (1, 2, 3)] if len(n) >= 8 else [10, 30, 100]


def _affluence(row, seuils):
    return sum(_avis(row) >= s for s in seuils)


def _vrai(s, a, row, affluence):
    """Le signe s de l'angle a est-il visible sur cette ligne ?"""
    if s.get("statut") and row.get("statut_site") not in s["statut"]:
        return False
    if s.get("point") and not any(p.startswith(s["point"]) for p in (row.get("points_site") or "").split(", ")):
        return False
    if s.get("reseau") and (s["reseau"] not in row or row[s["reseau"]]):  # colonne absente : réseaux non cherchés
        return False
    if s.get("outil") and not _vu(row, str(a.get("outil"))):
        return False
    if not s.get("avis_min", 0) <= _avis(row) <= s.get("avis_max", 10 ** 9) or affluence < s.get("affluence", 0):
        return False
    if _n(row.get("review_rating")) < s.get("note_min", 0):
        return False
    if s.get("note_max") and not 0 < _n(row.get("review_rating")) <= s["note_max"]:
        return False
    if sum(bool(_vrais(row, [c])) for c in METIER) < s.get("types_outils", 0):
        return False
    return all(_vu(row, t) for t in s.get("avec", ())) and not any(_vu(row, t) for t in s.get("sans", ()))


def _remplir(texte, row, a):
    an = re.search(rf"{solutions.OLD} (\d{{4}})", row.get("points_site") or "")
    return texte.replace("{avis}", _nb(row)).replace("{note}", _note(row)).replace("{annee}", an.group(1) if an else "") \
        .replace("{outil}", str(a.get("outil") or ""))


def nom_court(titre):
    """Le nom sans la réclame que certains ajoutent sur leur fiche (« Salon Léa | Coiffeur Namur »)."""
    t = " ".join("".join(c if c.isprintable() else " " for c in str(titre or "")).split())
    court = re.split(r"\s[|–—•]\s|\s-\s", t)[0].strip()
    return (court if len(court) >= 3 else t)[:60].strip()


def messages(p, a, row):
    """Objet, e-mail et message court pour un angle. Rien n'est envoyé : ce sont des brouillons."""
    s, vous = profil.signes()["signes"][a["signe"]], p["vous"]
    constat = _remplir(s["constat"], row, a)
    fiers = not s.get("chiffres") and _avis(row) >= 10 and _n(row.get("review_rating")) >= 4
    ouverture = f"Votre fiche Google affiche {_nb(row)} avis et une note de {_note(row)}" + (s.get("suite") or ". " + constat).rstrip() \
        if fiers else constat
    question, nom = a["question"].strip(), nom_court(row.get("title"))
    signature = str(vous.get("signature") or "").strip() or "\n".join(filter(None, (vous["prenom"].strip(), str(vous.get("entreprise") or "").strip())))
    source = "sur votre site" if row.get("contact_email") and row.get("statut_site") == solutions.ACTIVE else "en ligne"
    corps = ["Bonjour,", ouverture, f"{vous['presentation'].strip()} {p['services'][a['service']]['proposition'].strip()}", question, signature,
             f"P.-S. J'ai trouvé votre adresse {source}. Si vous ne voulez plus recevoir de message de ma part, répondez «\u00a0stop\u00a0» et je n'écrirai plus."]
    court = " ".join(filter(None, (f"Bonjour, {vous['prenom'].strip()}" + (f" de {vous['entreprise'].strip()}" if vous.get("entreprise") else "") + ".",
                                   ouverture, question, "Dites-moi si vous préférez que je ne vous recontacte pas.")))
    return {"objet": _remplir(s["objet"], row, a) + (f" ({nom})" if nom else ""), "message": "\n\n".join(filter(None, corps)), "message_court": court}


def exemple(a):
    """Une entreprise inventée qui montre le signe de l'angle, pour l'aperçu."""
    s = profil.signes()["signes"][a["signe"]]
    row = dict.fromkeys(solutions.FIELDS, "")
    row.update(title="Entreprise Exemple", statut_site=s.get("statut", [solutions.ACTIVE])[0], review_rating=str(min(4.6, s.get("note_max", 5))),
               review_count=str(min(120, s.get("avis_max", 120))), points_site=f"{solutions.OLD} 2017" if s.get("point") == solutions.OLD else "")
    return row


GRATUITS = {"gmail.com", "googlemail.com", "hotmail.com", "hotmail.fr", "hotmail.be", "outlook.com", "outlook.fr", "outlook.be", "live.com", "live.fr",
            "live.be", "msn.com", "yahoo.com", "yahoo.fr", "icloud.com", "me.com", "skynet.be", "telenet.be", "proximus.be", "voo.be", "scarlet.be",
            "belgacom.net", "orange.fr", "wanadoo.fr", "free.fr", "sfr.fr", "laposte.net", "bbox.fr", "neuf.fr", "gmx.com", "gmx.fr", "gmx.ch",
            "bluewin.ch", "pt.lu", "protonmail.com", "proton.me"}


def _marque(domaine):
    """« www.hotel-lea.be » -> « hotellea » : lea.be et lea.com sont sans doute la même maison."""
    return re.sub(r"[^a-z0-9]", "", solutions.root_domain(domaine).split(".")[0])


def _chez_lui(domaine, row):
    """L'adresse est-elle au nom de l'entreprise, et non de l'agence qui a fait son site ?"""
    site, lui = _marque(_hote(row.get("website") or "")), _marque(domaine)
    return bool(site and lui) and (site == lui or (min(len(site), len(lui)) >= 4 and (site in lui or lui in site)))


def adresse(row):
    """L'adresse à utiliser et son type. Une adresse impersonnelle de l'entreprise passe d'abord ; celle d'un
    autre domaine n'est jamais proposée (elle reste dans la colonne emails)."""
    choix = []
    for e in [e.strip() for e in (row.get("emails") or "").split(",") if "@" in e]:
        local, _, domaine = e.lower().rpartition("@")
        lui = _chez_lui(domaine, row)
        if lui or domaine in GRATUITS:
            generique = lui and _GENERIQUE.fullmatch(re.sub(r"[^a-z]", "", profil.plat(local)))
            choix.append((0 if generique else 1 if lui else 2, e))
    if not choix:
        return "", ""
    rang, e = min(choix, key=lambda c: c[0])
    return e, A_VERIFIER if rang else IMPERSONNELLE


def _hote(url):
    try:
        h = (urllib.parse.urlsplit(url if "//" in url else "//" + url).hostname or "").lower()
    except ValueError:
        return ""
    return h[4:] if h.startswith("www.") else h


_MAIL = re.compile(r"[a-z0-9._%+-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+", re.I)
_LIEN = re.compile(r"(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:/\S*)?", re.I)


def _adresse_web(url):
    """« https://www.facebook.com/ChezLea/?x=1 » -> « facebook.com/chezlea »."""
    try:
        u = urllib.parse.urlsplit(url if "//" in url else "//" + url)
    except ValueError:
        return ""
    return (_hote(url) + u.path.rstrip("/")).lower()


def refuse(row, liste):
    """A demandé à ne plus être contacté : même e-mail, même domaine, même page, même téléphone ou même nom.
    Une page Facebook ou une fiche de plateforme ne vaut que pour elle, pas pour tout le réseau."""
    mails = [m.lower() for m in _MAIL.findall(row.get("emails") or "")]
    hote, tel = _hote(row.get("website") or ""), re.sub(r"\D", "", row.get("phone") or "")
    partage = row.get("statut_site") in solutions.WITHOUT_SITE
    domaines = {solutions.root_domain(d) for d in [m.rpartition("@")[2] for m in mails] + ([hote] if hote and not partage else [])} - GRATUITS
    pages = {_adresse_web(row.get(k) or "") for k in ("website", "facebook", "instagram", "linkedin", "tiktok", "youtube", "x", "link")} - {""}
    noms = {profil.plat(row.get("title")), profil.plat(nom_court(row.get("title")))} - {""}
    for x in liste:
        ecrits = [m.lower() for m in _MAIL.findall(x)]
        if ecrits:
            if any(m in mails or solutions.root_domain(m.rpartition("@")[2]) in domaines for m in ecrits):
                return True
            continue
        if _LIEN.fullmatch(x):
            page = _adresse_web(x)
            if page in pages or solutions.root_domain(_hote(x)) in domaines:
                return True
            continue
        chiffres = re.sub(r"\D", "", x)
        if len(chiffres) >= 8 and not re.sub(r"(?i)t[ée]l(?:[ée]phone)?|gsm|mobile|portable|phone", "", x).upper().strip(" .:+()/-0123456789"):
            if tel.endswith(chiffres[-8:]):
                return True
        elif profil.plat(x) in noms:
            return True
    return False


def _racine(texte):
    """Sans accents ni pluriels : « Chambres d'hôtes » et « chambre d'hôte » se valent."""
    sans = re.sub(r"(?i)['’]s\b", "", str(texte or ""))  # « McDonald's » s'écrit aussi « McDonalds »
    return " ".join(re.sub(r"(?<=\w\w\w)[sx]$", "", m) for m in profil.plat(sans).split())


def _mot(mot, texte):
    """« restaurant » trouve « Restaurants italiens » ; « coiff* » trouve « Salon de coiffure »."""
    m = re.escape(_racine(mot))
    return bool(m) and bool(re.search(rf"\b{m}" + ("" if mot.rstrip().endswith("*") else r"\b"), _racine(texte)))


def _hors(row, c, liste):
    cat, titre = row.get("category") or "", row.get("title") or ""
    if re.search(r"d[ée]finitivement|permanent|dauerhaft", row.get("status") or "", re.I):
        return "fermé définitivement"
    if refuse(row, liste):
        return STOP
    if not any(_mot(m, cat) for m in c["categories"]):
        return AUTRE_METIER
    if any(_mot(m, titre) or _mot(m, cat) for m in c.get("exclure") or ()):
        return "écarté par le profil"
    return ""


def noter(row, p, c, seuils, adresses=1, liste=()):
    """Les FIELDS d'une ligne."""
    out = dict.fromkeys(FIELDS, "")
    out["contact_email"], out["type_email"] = adresse(row)
    pourquoi = _hors(row, c, liste)
    if pourquoi:
        return dict(out, priorite=HORS, score=0, raison=pourquoi)
    sig, affluence = profil.signes()["signes"], _affluence(row, seuils)
    fort = {}  # service -> son angle le plus fort
    for a in c["angles"]:
        if _vrai(sig[a["signe"]], a, row, affluence) and a["points"] > fort.get(a["service"], {"points": 0})["points"]:
            fort[a["service"]] = a
    ordre = sorted(fort, key=lambda s: -fort[s]["points"])
    faits = [f"{_nb(row)} avis" + (f", note {_note(row)}" if _n(row.get("review_rating")) else "")] if _avis(row) else []
    if ordre:
        a = fort[ordre[0]]
        besoin = min(100, a["points"] + min(2, len(ordre) - 1) * AUTRE_SERVICE)
        out.update(messages(p, a, dict(row, contact_email=out["contact_email"])), service=p["services"][ordre[0]]["nom"],
                   autre_service=", ".join(p["services"][s]["nom"] for s in ordre[1:]))
        faits.append(_remplir(sig[a["signe"]]["raison"], row, a) + CONTROLE * bool(sig[a["signe"]].get("a_verifier")))
    elif (row.get("statut_site") or "") in solutions.UNKNOWN:
        besoin = ILLISIBLE
        faits.append(f"{row.get('statut_site') or 'site non vérifié'} : à regarder à la main")
    else:
        besoin = SANS_ANGLE
        faits.append("rien de visible à lui proposer")
    rang = {"etablies": affluence, "petites": (2, 3, 2, 0)[affluence], "toutes": 2}[p["taille"]]
    payants = [t for t in _vrais(row, PAYANTS) if t not in profil.signes()["groupes"]["gratuits"]]
    potentiel = AVIS[rang] + NOTE * (_n(row.get("review_rating")) >= 4.2) + SITE * (row.get("statut_site") == solutions.ACTIVE) \
        + PUB * bool(_vu(row, "@publicite")) + OUTILS[min(2, len(payants))]
    total = round(math.sqrt(potentiel * besoin))
    priorite = next((k for k, least in SEUILS.items() if total >= least), "P3")
    if adresses >= ADRESSES:
        priorite = "P3"
        faits.append("plusieurs adresses sur le même site : décision sans doute prise au siège")
    return dict(out, priorite=priorite, score=total, raison=" ; ".join(faits), potentiel=potentiel, besoin=besoin)


def appliquer(rows, p, c):
    """Note toutes les lignes et trie : les meilleures d'abord, les hors cible à la fin."""
    # Seul un site à soi trahit une enseigne : des centaines d'entreprises partagent facebook.com
    sien = lambda r: _hote(r.get("website") or "") if r.get("statut_site") not in solutions.WITHOUT_SITE else ""
    hotes, liste = collections.Counter(filter(None, map(sien, rows))), profil.refus()
    seuils = paliers([r for r in rows if not _hors(r, c, liste)])
    for r in rows:
        r.update(noter(r, p, c, seuils, hotes.get(sien(r), 1), liste))
    rows.sort(key=lambda r: (r["priorite"], -r["score"], -_avis(r)))  # « P… » se trie avant « hors cible »
    return rows


def resume(rows):
    """Des comptes seulement, avec nos propres mots."""
    rangs = collections.Counter(r["priorite"] for r in rows)
    print("  " + (" · ".join(f"{k} : {rangs[k]}" for k in ("P1", "P2", "P3", HORS) if rangs[k]) or "aucune entreprise"))
    autres = sum(r["raison"] == AUTRE_METIER for r in rows)
    if autres * 3 > len(rows):
        print(f"  ⚠ {autres} sur {len(rows)} sont d'un autre métier : les mots de « categories » sont peut-être trop étroits")
    services = collections.Counter(r["service"] for r in rows if r["priorite"] in SEUILS and r["service"])
    if services:
        print("  à proposer (P1 et P2) : " + ", ".join(f"{s} ({n})" for s, n in services.most_common()))


def colonnes(fields):
    """Le score juste après le nom, là où on le lit d'abord."""
    reste = [f for f in fields if f not in FIELDS]
    i = reste.index("title") + 1 if "title" in reste else 0
    return reste[:i] + FIELDS + reste[i:]


def charger(cid):
    """Le profil et la cible, seulement si l'utilisateur a validé cette cible."""
    p = profil.lire()
    f = profil.fautes(p)
    if f:
        raise profil.Erreur("profil.json à corriger : " + " ; ".join(f[:5]))
    c = profil.cible(p, cid)
    if not profil.validee(p, c):
        raise profil.Erreur(f"La cible {cid} n'est pas validée par l'utilisateur (ou elle a changé depuis).")
    return p, c


def enregistrer(chemin, rows):
    """Réécrit une liste, avec « ; » : c'est ce qu'attend un Excel en français."""
    import csv
    import scrape
    fields = colonnes(list(rows[0]))
    with open(chemin, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore", delimiter=";")
        w.writeheader()
        w.writerows([{k: scrape.csv_safe(r.get(k, "")) for k in fields} for r in rows])


def main():
    import scrape
    ap = argparse.ArgumentParser(description="Renote une liste déjà récoltée avec le profil actuel, sans refaire la recherche.")
    ap.add_argument("fichier")
    ap.add_argument("--cible", required=True)
    a = ap.parse_args()
    try:
        p, c = charger(a.cible)
        rows = scrape.load_rows(a.fichier)
    except (profil.Erreur, OSError, ValueError) as e:
        sys.exit(f"✗ {e}")
    if not rows or "statut_site" not in rows[0]:
        sys.exit("✗ Ce fichier n'est pas une liste de ce programme (colonne statut_site absente).")
    import page
    try:
        enregistrer(a.fichier, appliquer(rows, p, c))
        resume(rows)
        dossier = os.path.dirname(os.path.abspath(a.fichier))
        html, n = page.refaire(dossier, p)
    except profil.Erreur as e:
        sys.exit(f"✗ {e}")
    except OSError as e:
        sys.exit(f"✗ Impossible d'écrire {e.filename or a.fichier} : fermez-le dans Excel, puis recommencez.")
    print(f"  enregistré : {os.path.abspath(a.fichier)}\n  messages : {html} ({n})")


if __name__ == "__main__":
    main()
