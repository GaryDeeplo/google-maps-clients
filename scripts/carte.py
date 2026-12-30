#!/usr/bin/env python3
"""Les entreprises d'un métier dans une ville, lues sur Google Maps.

    chercher(["restaurant"], "Namur", "be", "fr", 1) -> (lignes, avertissements)

La page de recherche donne la liste des fiches, puis chaque fiche est ouverte seule dans son onglet : ses valeurs ne
peuvent pas venir d'une voisine. Tout est lu dans la page affichée, par ses attributs (data-item-id, role) et non par
ses noms de style, qui changent souvent. Un CAPTCHA ou un frein de Google arrête tout : on ne contourne rien.
"""
import base64, collections, concurrent.futures, json, math, queue, re, statistics, struct, threading, time, unicodedata, urllib.parse
import navigateur

GOOGLE = "https://www.google.com"
PAR_CRAN = 20  # entreprises par cran de profondeur
PATIENCE = 20  # secondes sans rien de neuf avant de laisser une liste là
RAYON = 10     # km autour du centre : « tout près » de la ville
CHAMPS = ["title", "category", "address", "phone", "website", "review_count", "review_rating", "status", "link", "place_id",
          "reservations", "order_online"]
# Images et polices : rien de ce qu'on lit n'en dépend.
INUTILES = ["*://*.googleusercontent.com/*", "*://*.gstatic.com/*.png", "*://*.gstatic.com/*.gif", "*://fonts.gstatic.com/*",
            "*://www.google.com/maps/vt*", "*://streetviewpixels-pa.googleapis.com/*"]


class Bloque(Exception):
    """Google freine ou demande de prouver qu'on est humain. .lignes contient ce qui est déjà récolté."""
    def __init__(self, lignes=()):
        super().__init__("Google a freiné les recherches. Attendez quelques heures avant de recommencer.")
        self.lignes = list(lignes)


# ── Ce qui est lu dans la page ────────────────────────────────────────────────
# Où en est la page de recherche : bloque, accord, liste, fiche (un seul résultat, ouvert directement), ou rien encore.
ETAT = r"""(() => {
  if (location.pathname.startsWith('/sorry') || document.querySelector('#captcha-form, iframe[src*="recaptcha"]')) return 'bloque';
  if (location.hostname.startsWith('consent.') || document.querySelector('form [name=set_eom]')) return 'accord';
  if (document.querySelector('[role=feed] [role=article] a[href*="/maps/place/"]')) return 'liste';
  if (/\/maps\/place\/[^?]*!1s0x/.test(location.href) && document.querySelector('[role=main] h1')) return 'fiche';
  return '';
})()"""

# La page de consentement a deux formulaires : « Tout accepter » envoie set_sc et set_aps, « Tout refuser » seulement set_eom=true.
REFUSER = r"""(() => {
  const f = [...document.forms].find(f => f.querySelector('input[name=set_eom][value=true]') && !f.querySelector('[name=set_sc], [name=set_aps]'));
  const b = f && f.querySelector('button, input[type=submit]');
  if (b) b.click();
  return !!b;
})()"""

# Fait défiler la liste et rend l'adresse des fiches, sans les annonces. Google ne charge la suite que si la liste bouge :
# arrivé en bas, on remonte un peu, et le tour suivant redescend. Un paragraphe après la dernière fiche marque la fin.
DEFILER = r"""(() => {
  const f = document.querySelector('[role=feed]');
  if (!f) return null;
  const fiches = [...f.querySelectorAll('[role=article]')], derniere = fiches[fiches.length - 1];
  if (f.scrollTop + f.clientHeight >= f.scrollHeight - 5) f.scrollBy(0, -400); else f.scrollTo(0, f.scrollHeight);
  const annonce = a => a.querySelector('a[href*="/aclk"], a[href*="googleadservices"], [data-url*="adssettings"], [data-url*="aboutthisad"]');
  return {liens: fiches.filter(a => !annonce(a)).map(a => (a.querySelector('a[href*="/maps/place/"]') || {}).href || ''),
          fin: !!derniere && [...f.querySelectorAll('p')].some(p => !p.closest('[role=article]') && derniere.compareDocumentPosition(p) & 4)};
})()"""

# Une fiche. Rendue seulement quand l'onglet montre bien la fiche demandée et que deux lectures de suite sont identiques.
# « avant » : le haut de la fiche seulement, car le bas propose d'autres entreprises.
FICHE = r"""(() => {
  if (location.pathname.startsWith('/sorry') || document.querySelector('#captcha-form, iframe[src*="recaptcha"]')) return 'bloque';
  const h1 = document.querySelector('[role=main] h1'), page = h1 && h1.closest('[role=main]');
  if (!page || !location.href.includes('%s')) return '';
  const ligne = e => (e ? e.innerText : '').split('\n').map(t => t.replace(/[\ue000-\uf8ff]/g, '').trim()).find(t => t) || '';
  const un = s => page.querySelector(s), infos = un('[data-item-id]');
  if (!ligne(h1) || (!infos && !%s)) return '';
  const borne = infos || un('[role=tablist]');
  const avant = [...page.querySelectorAll('a[href], [role=img][aria-label], span, button')].filter(e => borne && e.compareDocumentPosition(borne) & 4);
  const image = avant.find(e => e.getAttribute('role') == 'img' && /^[1-5]([.,]\d)?\s/.test(e.getAttribute('aria-label')));
  const avis = avant.find(e => e.tagName == 'SPAN' && /^\([\d\s.,’']+\)$/.test(e.textContent.trim()));
  const cadre = infos && infos.closest('[role=region]') || page;
  const statut = ligne(cadre.querySelector('[data-item-id=oh], [jsaction*="openhours"]'));
  // Un hôtel a sa catégorie en simple texte, juste après la note, et non dans un bouton
  const texte = image && avant.find(e => e.tagName == 'SPAN' && (avis || image).compareDocumentPosition(e) & 4 && !image.contains(e)
                                         && !e.querySelector('div, button') && !e.closest('button, a, [role=dialog]') && /^\p{L}/u.test(ligne(e)));
  const lu = JSON.stringify({
    title: ligne(h1),
    category: ligne(avant.find(e => e.matches('button[jsaction$=".category"]')) || (ligne(texte) == statut ? null : texte)).replace(/\s*·$/, ''),
    address: ligne(un('[data-item-id=address]')),
    phone: ligne(un('[data-item-id^="phone:"]')),
    website: (un('a[data-item-id=authority]') || {}).href || '',
    status: statut,
    note: image ? image.getAttribute('aria-label') : '',
    avis: avis ? avis.textContent : '',
    boutons: avant.filter(e => e.tagName == 'A').map(e => [e.textContent.trim().codePointAt(0) || 0, e.href]),
    actions: [...page.querySelectorAll('a[data-item-id^="action:"]')].map(e => [e.textContent.trim().codePointAt(0) || 0, e.href]),
  });
  if (window.dejaLu === lu) return lu;
  window.dejaLu = lu;
  return '';
})()"""

# Google dessine ses icônes avec une police : le même caractère dans toutes les langues.
RESERVER, COMMANDER = 0xE878, 0xEA74


# ── De la page à la ligne ─────────────────────────────────────────────────────
def _web(adresse):
    return adresse if re.match(r"https?://[^/\s]+\.[^/\s]+", adresse or "", re.I) else ""


def _source(adresse):
    hote = (urllib.parse.urlsplit(adresse).hostname or "").lower()
    return hote[4:] if hote.startswith("www.") else hote


def _liens(lu, icone):
    """Les liens de réservation ou de commande, en JSON. Le bouton de Google seulement s'il n'y a pas de partenaire."""
    adresses = [_web(a) for i, a in lu["actions"] if i == icone] or [_web(a) for i, a in lu["boutons"] if i == icone]
    # Le bouton de Google traîne une longue adresse de provenance ; sa page de réservation tient dans le chemin
    adresses = [a.split("?")[0] if "/maps/reserve/" in a else a for a in adresses if a]
    return json.dumps([{"link": a, "source": _source(a)} for a in dict.fromkeys(adresses)], ensure_ascii=False) if adresses else ""


def _ligne(lu, lien, identifiant):
    note = re.match(r"([1-5])(?:[.,](\d))?\s", lu["note"])
    return {"title": lu["title"], "category": lu["category"], "address": lu["address"],
            "phone": lu["phone"] if re.fullmatch(r"\+?[\d\s()./-]{5,}", lu["phone"]) else "", "website": _web(lu["website"]),
            "review_count": re.sub(r"\D", "", lu["avis"]), "review_rating": f"{note[1]}.{note[2] or 0}" if note else "",
            "status": lu["status"], "link": lien, "place_id": identifiant,
            "reservations": _liens(lu, RESERVER), "order_online": _liens(lu, COMMANDER)}


def _fiche(adresse):
    """(numéro interne, adresse stable, place_id, latitude, longitude) d'après l'adresse d'une fiche."""
    m = re.search(r"/maps/place/([^/?]*)/[^?]*!1s(0x[0-9a-f]+):(0x[0-9a-f]+)", adresse or "")
    if not m:
        return None
    nom, a, b = m.groups()
    # Le place_id officiel de Google contient les deux mêmes nombres, rangés autrement
    octets = struct.pack("<BBBQBQ", 10, 18, 9, int(a, 16), 17, int(b, 16))
    ou = re.search(r"!3d(-?[\d.]+)!4d(-?[\d.]+)", adresse)
    return (f"{a}:{b}", f"{GOOGLE}/maps/place/{nom}/data=!4m2!3m1!1s{a}:{b}", base64.urlsafe_b64encode(octets).decode().rstrip("="),
            float(ou[1]) if ou else None, float(ou[2]) if ou else None)


# ── Dans la ville ? ───────────────────────────────────────────────────────────
def _plat(texte):
    sans = "".join(c for c in unicodedata.normalize("NFKD", texte or "") if not unicodedata.combining(c))
    return " " + " ".join(re.findall(r"\w+", sans.lower())) + " "


def _dans(adresse, ville):
    """La ville est-elle dans l'adresse ? Pas dans la rue : la « Chaussée de Namur » est souvent ailleurs."""
    morceaux = adresse.split(",")
    return _plat(ville) in _plat(" ".join(morceaux[1:] if len(morceaux) > 2 else morceaux))


def _km(a, b):
    x = math.radians(b[1] - a[1]) * math.cos(math.radians((a[0] + b[0]) / 2))
    return 6371 * math.hypot(x, math.radians(b[0] - a[0]))


def _garder(trouvees, ville):
    """Écarte ce qui est loin de la ville ou dans un autre pays. trouvees : [(ligne, (latitude, longitude) ou None)]."""
    trouvees = [(l, ou) for l, ou in trouvees if _plat(l["title"]) != _plat(ville)]  # la ville elle-même a une fiche
    dedans = [(l, ou) for l, ou in trouvees if _dans(l["address"], ville)]
    points = [ou for _, ou in dedans if ou]
    if not points:
        return [l for l, _ in trouvees], [f"Aucune adresse à {ville} : Google a peut-être compris un autre endroit, vérifiez la liste."] if trouvees else []
    centre = [statistics.median(p[i] for p in points) for i in (0, 1)]
    dernier = lambda l: l["address"].rpartition(",")[2].strip()  # le pays, que Google ajoute pour un visiteur d'ailleurs
    pays = collections.Counter(dernier(l) for l, _ in dedans).most_common(1)[0][0]
    bonnes = [l for l, ou in trouvees if (not l["address"] or dernier(l) == pays) and (_dans(l["address"], ville) or ou and _km(centre, ou) <= RAYON)]
    n = len(trouvees) - len(bonnes)
    return bonnes, [f"{n} entreprise(s) à plus de {RAYON} km de {ville} ou dans un autre pays, écartée(s)."] if n else []


# ── La recherche ──────────────────────────────────────────────────────────────
def _verifier(onglet, etat=""):
    if etat == "bloque" or onglet.freine:
        raise Bloque


def _attendre_liste(onglet, delai=15):
    """L'état de la page de recherche, une fois le consentement refusé. Vide : aucun résultat reconnu."""
    _verifier(onglet)
    etat = onglet.attendre(ETAT, delai)
    if etat == "accord":
        if onglet.evaluer(REFUSER):
            etat = onglet.attendre(f"(e => e == 'accord' ? '' : e)({ETAT})", delai) or onglet.evaluer(ETAT)
        if etat == "accord":
            raise navigateur.Erreur("Google demande un accord sur les cookies que ce programme ne sait pas refuser.")
    _verifier(onglet, etat)
    return etat


def _lister(onglet, voulu):
    """Les adresses des fiches, jusqu'à en avoir voulu ou jusqu'au bout de la liste, et True si elle s'est arrêtée avant."""
    vues, bouge, au_bout = {}, time.monotonic(), False
    while len(vues) < voulu and time.monotonic() - bouge < PATIENCE:
        page = onglet.evaluer(DEFILER)
        _verifier(onglet)
        for adresse in (page or {}).get("liens", ()):
            f = _fiche(adresse)
            if f and f[0] not in vues:
                vues[f[0]], bouge = f, time.monotonic()
        if not page or page["fin"]:
            au_bout = bool(page)
            break
        time.sleep(0.4)
    return list(vues.values())[:voulu], len(vues) < voulu and not au_bout


def _lire_fiche(onglet, f, options):
    """Ouvre une fiche et rend sa ligne, ou None si elle n'a pas pu être lue."""
    onglet.aller(f[1] + "?" + options)
    _verifier(onglet)
    lu = onglet.attendre(FICHE % (f[0], "false"), 10) or onglet.attendre(FICHE % (f[0], "true"), 2)
    _verifier(onglet, lu)
    return _ligne(json.loads(lu), f[1], f[2]) if lu else None


def _lire_fiches(nav, fiches, options, lignes):
    """Lit les fiches dans quelques onglets à la fois et les ajoute à lignes. Rend le nombre d'échecs."""
    onglets, arret, echecs = queue.Queue(), threading.Event(), []
    for _ in range(min(len(fiches), navigateur.ONGLETS)):
        onglets.put(None)

    def tache(f):
        if arret.is_set():
            return
        onglet = onglets.get()
        try:
            onglet = onglet or nav.onglet(INUTILES)
            ligne = _lire_fiche(onglet, f, options)
            if ligne:
                lignes[f[0]] = (ligne, (f[3], f[4]) if f[3] is not None else None)
            else:
                echecs.append(f)
        except navigateur.Erreur:  # onglet planté ou page trop lente : cette fiche seulement, puis un onglet neuf
            echecs.append(f)
            if onglet:
                onglet.fermer()
            onglet = None
            if nav.mort:
                arret.set()
        except Bloque:
            arret.set()
            raise
        finally:
            onglets.put(onglet)

    fils = concurrent.futures.ThreadPoolExecutor(navigateur.ONGLETS)
    try:
        taches = [fils.submit(tache, f) for f in fiches]
        while concurrent.futures.wait(taches, 0.5).not_done:  # par petits délais : Windows n'entend pas Ctrl+C pendant une attente
            pass
        for t in taches:
            t.result()
        if nav.mort:
            raise navigateur.Erreur("Le navigateur s'est arrêté.")
    except BaseException:
        arret.set()
        nav.fermer()  # débloque tout de suite les fils en attente
        raise
    finally:
        fils.shutdown()
        while not onglets.empty():
            onglet = onglets.get()
            if onglet:
                onglet.fermer()
    return len(echecs)


def chercher(recherches, ville, pays, langue, profondeur, dire=print):
    """Les entreprises, une ligne chacune, sans doublon, et les avertissements à montrer. Lève Bloque si Google freine,
    navigateur.Absent sans navigateur, navigateur.Erreur si rien n'a pu être lu."""
    pays, langue = pays.lower(), langue.lower()
    region = urllib.parse.urlencode({"hl": langue, "gl": pays})
    # Vu d'un autre pays, Google écrit le téléphone sous sa forme internationale et ajoute le pays à l'adresse
    dehors = urllib.parse.urlencode({"hl": langue, "gl": "be" if pays == "us" else "us"})
    lignes, ordre, avertissements, echecs, vides = {}, [], [], 0, 0  # lignes : numéro -> (ligne, position)
    en_ordre = lambda: _garder([lignes[k] for k in ordre if k in lignes], ville)
    try:
        with navigateur.Navigateur() as nav:
            for i, mots in enumerate(recherches, 1):
                onglet = nav.onglet(INUTILES)
                nom_pays = onglet.evaluer(f"new Intl.DisplayNames([{json.dumps(langue)}], {{type: 'region'}}).of({json.dumps(pays.upper())})")
                onglet.aller(f"{GOOGLE}/maps/search/{urllib.parse.quote_plus(' '.join((mots, ville, nom_pays)))}?{region}")
                etat, coupee = _attendre_liste(onglet), False
                if etat == "fiche":
                    fiches = [_fiche(onglet.evaluer("location.href"))]
                else:
                    fiches, coupee = _lister(onglet, PAR_CRAN * profondeur) if etat == "liste" else ([], False)
                if coupee:
                    avertissements.append(f"La recherche « {mots} » s'est arrêtée avant la fin de la liste, à {len(fiches)} entreprise(s) : relancez-la pour avoir la suite.")
                onglet.fermer()
                vides += not fiches
                neuves = [f for f in fiches if f and f[0] not in ordre]
                ordre += [f[0] for f in neuves]
                dire(f"Recherche {i} sur {len(recherches)} : {len(fiches)} fiche(s), dont {len(neuves)} nouvelle(s)")
                if neuves:
                    echecs += _lire_fiches(nav, neuves, dehors, lignes)
    except Bloque:
        raise Bloque(en_ordre()[0]) from None
    except navigateur.Erreur:
        if not lignes:
            raise
        avertissements.append("Le navigateur s'est arrêté avant la fin : la liste est incomplète.")
    bonnes, remarques = en_ordre()
    avertissements += remarques
    if echecs:
        avertissements.append(f"{echecs} fiche(s) n'ont pas pu être lues.")
    if vides:
        avertissements.append(f"{vides} recherche(s) sans résultat, ou page de Google que ce programme ne reconnaît pas.")
    if bonnes and not any(l["review_count"] for l in bonnes):
        avertissements.append("Google n'affiche pas le nombre d'avis à ce navigateur : la colonne est vide, l'affluence n'est pas connue.")
    return bonnes, avertissements
