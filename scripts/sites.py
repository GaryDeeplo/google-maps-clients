#!/usr/bin/env python3
"""Lire le site de chaque entreprise : e-mails, réseaux sociaux, outils utilisés, état du site.

    lire(lignes)   remplit chaque ligne sur place : emails, RESEAUX et solutions.FIELDS

Les adresses viennent de fiches écrites par des inconnus. Chaque connexion va donc à une IP publique vérifiée, jamais à
une seconde résolution du nom, et chaque redirection repasse le contrôle. Rien de ce qui est lu n'est affiché.
"""
import collections, concurrent.futures, html as _html, http.client, io, ipaddress, re, socket, ssl, threading, time, unicodedata, urllib.parse, zlib
import solutions

ENSEMBLE = 16          # sites lus à la fois
AGENT = "Mozilla/5.0 (compatible; google-maps-clients/2)"
TAILLE = 3_000_000     # octets par page, une fois décompressée
DELAI, DELAI_SITE = 12, 45  # secondes, pour une page (redirections comprises) et pour un site entier
REDIRECTIONS, AUTRES_PAGES = 5, 3
RESEAUX = ["instagram", "facebook", "linkedin", "tiktok", "youtube", "x"]


# ── Aller chercher une page ───────────────────────────────────────────────────
Page = collections.namedtuple("Page", "adresse html code")  # code : statut HTTP, solutions.BAD_CERT, CLOSED, ou None sans réponse


class _Echec(Exception):
    def __init__(self, code=None):
        self.code = code


def _publique(ip):
    """Une adresse d'Internet, et rien d'autre. En IPv6 : l'espace public seulement, sans les formes qui cachent une IPv4."""
    ip = ipaddress.ip_address(ip.split("%")[0])
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        return False
    return ip.version == 4 or (ip in ipaddress.ip_network("2000::/3") and ip.sixtofour is None and ip.teredo is None)


_noms = concurrent.futures.ThreadPoolExecutor(ENSEMBLE)  # la résolution d'un nom n'a pas de délai à elle


def _connecter(hote, port, fin):
    """Une connexion à la première IP publique du nom qui répond."""
    try:
        trouvees = _noms.submit(socket.getaddrinfo, hote, port, type=socket.SOCK_STREAM).result(max(0.1, fin - time.monotonic()))
    except (OSError, UnicodeError, concurrent.futures.TimeoutError):
        raise _Echec from None
    for ip in list(dict.fromkeys(t[4][0] for t in trouvees if _publique(t[4][0])))[:3]:
        try:
            return socket.create_connection((ip, port), max(0.1, min(6, fin - time.monotonic())))
        except OSError:
            continue
    raise _Echec


class _Lecture(io.RawIOBase):
    """Lit une connexion sans dépasser l'heure de fin, même si le serveur envoie ses octets un par un."""
    def __init__(self, prise, fin):
        self.prise, self.fin = prise, fin

    def readable(self):
        return True

    def readinto(self, bloc):
        reste = self.fin - time.monotonic()
        if reste <= 0:
            raise socket.timeout()
        self.prise.settimeout(reste)
        return self.prise.recv_into(bloc)

    def makefile(self, *_):
        return io.BufferedReader(self)


def _chiffrer(prise, hote):
    contexte = ssl.create_default_context()
    try:
        return contexte.wrap_socket(prise, server_hostname=hote)
    except ssl.SSLCertVerificationError as e:
        # 20 et 21 : il manque un maillon que les navigateurs vont chercher eux-mêmes. Le visiteur ne voit aucune alerte.
        raise _Echec("maillon" if e.verify_code in (20, 21) else solutions.BAD_CERT) from None
    except (OSError, ValueError):
        raise _Echec(solutions.CLOSED) from None


def _demander(u, fin, verifier=True):
    """Une seule requête GET, sans suivre les redirections. Rend la réponse et sa connexion."""
    prise = _connecter(u.hostname, u.port or (443 if u.scheme == "https" else 80), fin)
    try:
        prise.settimeout(max(0.1, fin - time.monotonic()))
        if u.scheme == "https" and verifier:
            prise = _chiffrer(prise, u.hostname)
        elif u.scheme == "https":  # page publique, sans rien envoyer de privé
            libre = ssl.create_default_context()
            libre.check_hostname, libre.verify_mode = False, ssl.CERT_NONE
            prise = libre.wrap_socket(prise, server_hostname=u.hostname)
        chemin = urllib.parse.quote(u.path or "/", safe="/%:@!$&'()*+,;=~-._") + ("?" + urllib.parse.quote(u.query, safe="/%:@!$&'()*+,;=~-._?[]") if u.query else "")
        prise.sendall((f"GET {chemin} HTTP/1.1\r\nHost: {u.netloc}\r\nUser-Agent: {AGENT}\r\nAccept: text/html,*/*;q=0.5\r\n"
                       "Accept-Language: fr,nl;q=0.8,en;q=0.6\r\nAccept-Encoding: gzip\r\nConnection: close\r\n\r\n").encode("ascii"))
        reponse = http.client.HTTPResponse(_Lecture(prise, fin), method="GET")
        reponse.begin()
        return reponse, prise
    except _Echec as e:
        prise.close()
        if e.code == "maillon":
            return _demander(u, fin, verifier=False)
        raise
    except (OSError, http.client.HTTPException, ValueError):
        prise.close()
        raise _Echec(None if time.monotonic() >= fin else solutions.CLOSED) from None


def _controler(adresse):
    """L'adresse découpée, ou _Echec si elle n'est pas en http(s) sur les ports ordinaires."""
    try:
        u = urllib.parse.urlsplit(re.sub(r"[\x00-\x20\x7f]", "", adresse))
        port, hote = u.port, (u.hostname or "").encode("idna").decode()
    except (ValueError, UnicodeError):
        raise _Echec from None
    if u.scheme not in ("http", "https") or not hote or port not in (None, 80, 443):
        raise _Echec
    return u._replace(netloc=(f"[{hote}]" if ":" in hote else hote) + (f":{port}" if port else ""), fragment="")


def _corps(reponse):
    """Le corps décompressé, coupé à TAILLE : une petite page piégée ne peut pas remplir la mémoire."""
    codage = (reponse.getheader("Content-Encoding") or "").strip().lower()
    if codage not in ("", "identity", "gzip"):
        raise _Echec(solutions.CLOSED)  # une compression qu'on n'a pas demandée
    defaire = zlib.decompressobj(31) if codage == "gzip" else None
    morceaux, reste = [], TAILLE
    while reste > 0:
        try:
            bloc = reponse.read1(65536)
        except (http.client.HTTPException, ValueError):
            break  # connexion coupée avant la fin : ce qui est arrivé suffit
        if not bloc:
            break
        if defaire:
            try:
                bloc = defaire.decompress(bloc, reste)
            except zlib.error:
                break
        morceaux.append(bloc[:reste])
        reste -= len(bloc)
    return b"".join(morceaux)


def _texte(octets, genre):
    m = re.search(r"charset=[\"']?([\w-]+)", genre) or re.search(rb"<meta[^>]{0,200}charset=[\"']?([\w-]+)", octets[:4096], re.I)
    declare = m[1] if m else "utf-8"
    for codage in ("utf-8", declare if isinstance(declare, str) else declare.decode("ascii"), "cp1252"):
        try:
            return octets.decode(codage)
        except (UnicodeDecodeError, LookupError):
            continue
    return octets.decode("utf-8", "replace")


def _assainir(code):
    """Retire les commentaires, borne les longs scripts et referme ce qui est resté ouvert. Une page faite exprès de milliers
    de balises ouvertes ferait sinon tourner les recherches de texte pendant des minutes."""
    out, i = [], 0
    while True:
        j = code.find("<!--", i)
        k = code.find("-->", j + 4) if j >= 0 else -1
        out.append(code[i:j] if j >= 0 else code[i:])
        if k < 0:
            out.append(code[j + 4:].replace("<!--", " ") if j >= 0 else "")
            break
        i = k + 3
    code = "".join(out)
    for balise in ("script", "style", "noscript"):
        bas, out, i = code.lower(), [], 0
        if len(bas) != len(code):  # quelques lettres rares changent de longueur en minuscules
            bas = "".join(c.lower() if c < "\x80" else c for c in code)
        while True:
            j = bas.find("<" + balise, i)
            k = bas.find("</" + balise, j) if j >= 0 else -1
            if k < 0:
                reste = code[i:]
                out.append(re.sub("(?i)<(?=" + balise + ")", " ", reste) if j >= 0 else reste)
                break
            out.append(code[i:min(k, j + 150_000)] + (">" if k > j + 150_000 else ""))
            i = k
            fin = bas.find(">", k)
            out.append(code[k:fin + 1] if fin >= 0 else "")
            i = fin + 1 if fin >= 0 else len(code)
        code = "".join(out)
    ouvertes = r"<(?=[^<>]*<)"  # un « < » suivi d'un autre avant tout « > »
    return re.sub(ouvertes, " ", code) if len(re.findall(ouvertes, code)) > 5000 else code


def _ailleurs(adresse):
    """Réseau social ou plateforme : jamais lu, ce qui s'y trouve n'est pas à l'entreprise."""
    try:
        return bool(_domaine_social(adresse)) or solutions.is_platform(adresse)
    except ValueError:
        return False


def _telecharger(adresse, genres=("text/", "application/xhtml")):
    """La page, redirections suivies et contrôlées une à une."""
    fin = time.monotonic() + DELAI
    try:
        for _ in range(REDIRECTIONS + 1):
            u = _controler(adresse)
            adresse = u.geturl()
            if _ailleurs(adresse):
                return Page(adresse, "", None)
            reponse, prise = _demander(u, fin)
            with prise:
                suite = reponse.getheader("Location")
                if reponse.status in (301, 302, 303, 307, 308) and suite:
                    adresse = urllib.parse.urljoin(adresse, suite)
                    continue
                genre = (reponse.getheader("Content-Type") or "text/html").lower()
                texte = _texte(_corps(reponse), genre) if reponse.status == 200 and genre.startswith(genres) else ""
                if texte.strip():
                    return Page(adresse, _assainir(texte) if "script" not in genre else texte, 200)
                # Il répond, mais pas avec une page : contrôle anti-robot (202), PDF… Le site existe.
                return Page(adresse, "", reponse.status if reponse.status >= 400 else solutions.CLOSED)
        return Page(adresse, "", solutions.CLOSED)  # des redirections sans fin, souvent faute de cookies
    except _Echec as e:
        return Page(adresse, "", e.code)
    except (OSError, ValueError):  # délai dépassé pendant la lecture, redirection illisible
        return Page(adresse, "", None)


class _Lecteur:
    """Ne lit jamais deux fois la même page, même demandée par deux sites en même temps."""
    def __init__(self):
        self.pages, self.verrou, self.fini = {}, threading.Lock(), False

    def __call__(self, adresse, *genres):
        if self.fini:
            return Page(adresse, "", None)
        cle = adresse.partition("#")[0].rstrip("/")
        with self.verrou:
            attente = self.pages.get(cle)
            nouvelle = attente is None
            if nouvelle:
                attente = self.pages[cle] = concurrent.futures.Future()
        if nouvelle:
            page = Page(adresse, "", None)
            try:
                page = _telecharger(adresse, *genres)
            finally:
                attente.set_result(page)
        return attente.result()


# ── Les e-mails ───────────────────────────────────────────────────────────────
_FAUX_DOMAINES = re.compile(r"(?:^|\.)(?:exemple|example|domaine?|yourdomain|votredomaine|votresite|yoursite|monsite|mysite|mydomain|mondomaine|email|"
                            r"test|company|entreprise|acme|jouwdomein|sentry|ingest|sentry-next|wixpress|wix|squarespace|shopify|wordpress|webflow|"
                            r"godaddy|ovh|ovhcloud|one|combell|hostinger|infomaniak|gandi|ionos|jimdo|webador|weebly|prestashop|elementor|"
                            r"w3|schema|googleapis|gstatic|cloudflare|jquery|github|mozilla|apple|adobe|"
                            r"apd-gba|cnil|cnpd|autoriteprotectiondonnees|gegevensbeschermingsautoriteit|dataprotectionauthority)\.[a-z.]{2,6}$|\.(?:sentry|wixpress)\.")
_FAUX_NOMS = re.compile(r"ex[ae]mple|(?:votre|your|jouw|uw|mon|my)[._-]?(?:e-?mail|nom|name|naam|adresse|address)|"
                        r"(?:pr[ée]nom|voornaam|firstname|first|nom|name|naam|user|username|utilisateur|test|xxx+|(?:john|jane|jean)[._-]?(?:doe|dupont))"
                        r"(?:[._-]?(?:nom|name|naam|lastname|last))?@|no[._-]?reply|ne[._-]?pas[._-]?repondre|[0-9a-f]{24,}")
_FICHIERS = re.compile(r"\.(?:png|jpe?g|gif|webp|avif|svg|ico|bmp|css|js|json|html?|php|aspx?|pdf|zip|mp[34]|webm|woff2?|ttf|x|min)$")
_CACHE = re.compile(r"([\w.+-]{1,64})\s{0,3}[\[({]\s{0,3}(?:at|arobase|arobas|a|@|apestaartje)\s{0,3}[\])}]\s{0,3}"
                    r"([\w-]{1,63}(?:\s{0,3}(?:\.|[\[({]\s{0,3}(?:dot|point|punt|\.)\s{0,3}[\])}]|\s(?:dot|point|punt)\s)\s{0,3}[\w-]{2,63}){1,3})", re.I)


def _clair(code, scripts=False):
    """La page sans les échappements du JSON et du HTML ni, sauf demande, les scripts autres que des données."""
    if not scripts:
        code = re.sub(r"<script\b(?![^>]{0,500}json)[^>]{0,2000}>.{0,160000}?</script>|<style\b.{0,160000}?</style>", " ", code, flags=re.I | re.S)
    code = re.sub(r"\\u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), code.replace("\\/", "/"))
    return _html.unescape(code)


def _cloudflare(code):
    """Cloudflare cache une adresse en la mélangeant à son premier octet."""
    octets = bytes.fromhex(code[:len(code) // 2 * 2])
    return bytes(o ^ octets[0] for o in octets[1:]).decode("utf-8", "replace") if octets else ""


# Une page légale cite aussi l'agence web, l'hébergeur ou une autorité : on n'y prend que les adresses du site ou d'une boîte personnelle
_LEGALE = re.compile(r"legal|mention|privac|vie-priv|confiden|cookie|gdpr|rgpd|cgv|cgu|conditions|voorwaarden|disclaimer|datenschutz|impressum", re.I)
_BOITES = re.compile(r"@(?:gmail|googlemail|hotmail|outlook|live|msn|yahoo|ymail|icloud|me|mac|aol|gmx|proton|protonmail|skynet|proximus|telenet|scarlet|"
                     r"voo|belgacom|orange|wanadoo|free|sfr|neuf|laposte|bbox|numericable|bluewin|web|t-online|ziggo|kpnmail|pt)\.[a-z.]{2,6}$")


def _emails(code, hote):
    """Les adresses de la page, celles du domaine du site d'abord, puis celles qu'on peut cliquer."""
    clair = _clair(code)
    sur = [_cloudflare(h) for h in re.findall(r"(?:data-cfemail=[\"']|/email-protection#)([0-9a-fA-F]{8,400})", clair)]
    sur += [urllib.parse.unquote(m) for m in re.findall(r"mailto:([^\"'?>\s<]{5,200})", clair, re.I)]
    texte = re.sub(r"</?(?:b|i|em|strong|span|wbr|font)\b[^>]{0,500}>", "", clair)  # « info<span>@</span>site.be »
    texte = urllib.parse.unquote(re.sub(r"<[^>]{0,5000}>", lambda m: " " + m[0] + " ", texte))
    caches = [f"{m[1]}@" + re.sub(r"\s*[\[({]?\s*\b(?:dot|point|punt)\b\s*[\])}]?\s*|\s*[\[({]\s*\.\s*[\])}]\s*|\s*\.\s*", ".", m[2], flags=re.I)
              for m in _CACHE.finditer(texte)]
    rangs = {}
    for rang, bloc in ((1, " ".join(sur)), (2, texte), (2, " ".join(caches))):
        for m in re.finditer("@", bloc):
            # Une lettre accentuée juste avant : « brasseriefrançois@… » ne doit pas donner « ois@… »
            avant = re.search(r"(?<![\w.%+-])[a-z0-9_][a-z0-9._%+-]{0,63}$", bloc[max(0, m.start() - 65):m.start()], re.I)
            apres = re.match(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){1,4}[a-z]{2,15}(?![\w@])", bloc[m.end():m.end() + 260], re.I)
            if avant and apres:
                domaine = apres[0].lower()
                adresse = f"{avant[0].lower()}@{domaine}"
                if not (_FAUX_DOMAINES.search(domaine) or _FAUX_NOMS.match(adresse) or _FICHIERS.search(domaine)):
                    chez_lui = solutions.root_domain(domaine) == solutions.root_domain(hote)
                    rangs[adresse] = min(rangs.get(adresse, 9), 0 if chez_lui else rang)
    return sorted(rangs, key=rangs.get)  # tri stable : à rang égal, l'ordre de la page


# ── Les réseaux sociaux ───────────────────────────────────────────────────────
_SOCIAL = {"facebook.com": "facebook", "fb.com": "facebook", "instagram.com": "instagram", "linkedin.com": "linkedin", "tiktok.com": "tiktok",
           "youtube.com": "youtube", "twitter.com": "x", "x.com": "x"}
_LIEN = re.compile(r"(?:https?:)?//(?:[a-z0-9-]{1,30}\.){0,2}(?:%s)/[^\s\"'<>\\)]{1,300}|(?<=[\"'])(?:www\.)?(?:%s)/[^\s\"'<>\\)]{1,300}"
                   % (("|".join(map(re.escape, _SOCIAL)),) * 2), re.I)
# Pages du réseau lui-même, boutons de partage, et comptes des outils qui fabriquent les sites
_PAS_UN_PROFIL = set("""
sharer sharer.php share share.php shareArticle dialog plugins tr login login.php events event.php watch photo photo.php photos video videos
story.php permalink.php hashtag help policies policy.php policy privacy legal business ads about groups marketplace gaming reel reels stories media home
home.php facebook meta fbml 2008 people pages pg p tv explore accounts developer directory direct web intent search i tos terms settings notifications
messages compose jobs feed sharing instagram twitter x linkedin tiktok youtube embed discover tag music download n en fr nl
wix wixcom wixsite shopify wordpress wordpressdotcom wordpresscom squarespace webflow jimdo jimdo_com elementor elemntor godaddy weebly prestashop odoo
webador hostinger ovh ovhcloud ionos one.com combell duda strikingly zyro site123 e-monsite wixstudio builtwithwix cloudflare google mailchimp zenchef
thefork tripadvisor ubereats deliveroo takeaway booking airbnb planity doctolib salonkee treatwell
username yourusername votrepage yourpage profile user share_channel""".lower().split())


def _domaine_social(adresse):
    try:
        hote = (urllib.parse.urlsplit(adresse if "//" in adresse else "//" + adresse).hostname or "").lower()
    except ValueError:
        return ""
    return next((r for d, r in _SOCIAL.items() if hote == d or hote.endswith("." + d)), "")


def _reseau(adresse):
    """(réseau, adresse propre du profil), ou None si ce n'est pas un profil."""
    reseau = _domaine_social(adresse)
    if not reseau:
        return None
    u = urllib.parse.urlsplit(adresse if "//" in adresse else "//" + adresse)
    if not re.fullmatch(r"(?:(?:www|web|m|mobile|mbasic|[a-z]{2}(?:-[a-z]{2})?)\.)?[a-z]+\.com", u.hostname):
        return None  # developers.facebook.com, business.facebook.com…
    pas = [p for p in urllib.parse.unquote(u.path).strip().split("/") if p]
    un, deux, reste = (pas + ["", ""])[0], (pas + ["", ""])[1], pas[1:]
    bon = lambda nom, forme: re.fullmatch(forme, nom) and nom.lower().lstrip("@") not in _PAS_UN_PROFIL
    if reseau == "facebook":
        numero = urllib.parse.parse_qs(u.query).get("id", [""])[0]
        if un.lower() == "profile.php":
            return (reseau, f"https://www.facebook.com/profile.php?id={numero}") if re.fullmatch(r"\d{5,20}", numero) else None
        if un.lower() in ("pages", "people", "p", "pg") and deux:  # pages/Nom/123, people/Nom/123, p/Nom-123
            if un.lower() == "pg":
                return _reseau("//facebook.com/" + deux)
            fin = pas[2] if len(pas) > 2 else ""
            if (un.lower() == "p" and re.search(r"\d{6,}$", deux)) or re.fullmatch(r"\d{5,20}", fin):
                return reseau, "https://www.facebook.com/" + urllib.parse.quote("/".join(pas[:2] if un.lower() == "p" else pas[:3]))
            return None
        # Une page de rubrique mène au profil ; une publication, une photo ou un événement, non
        if bon(un, r"[\w.\-]{2,80}") and not un.lower().endswith(".php") and (not reste or reste[0].lower() in ("about", "reviews", "services", "menu", "shop", "mentions", "info")):
            return reseau, "https://www.facebook.com/" + urllib.parse.quote(un)
    elif reseau == "instagram" and not reste and bon(un, r"[A-Za-z0-9._]{2,30}"):
        return reseau, f"https://www.instagram.com/{un}/"
    elif reseau == "linkedin" and un.lower() in ("company", "school", "showcase", "in") and bon(deux, r"[^\s?&#]{2,100}"):
        return reseau, f"https://www.linkedin.com/{un.lower()}/{urllib.parse.quote(deux)}"
    elif reseau == "tiktok" and not reste and bon(un, r"@[\w.]{2,30}"):
        return reseau, f"https://www.tiktok.com/{un}"
    elif reseau == "youtube":
        if bon(un, r"@[\w.\-·]{3,40}"):
            return reseau, f"https://www.youtube.com/{urllib.parse.quote(un, safe='@')}"
        if un.lower() in ("channel", "c", "user") and bon(deux, r"[\w.\-]{2,60}"):
            return reseau, f"https://www.youtube.com/{un.lower()}/{urllib.parse.quote(deux)}"
    elif reseau == "x" and not reste and bon(un, r"@?[A-Za-z0-9_]{2,15}"):
        return reseau, f"https://x.com/{un.lstrip('@')}"
    return None


def _colle(texte):
    return "".join(re.findall(r"[a-z0-9]", unicodedata.normalize("NFKD", texte or "").lower()))


def _reseaux(code, noms):
    """Un profil par réseau. Le pied de page montre parfois aussi celui de l'agence web : on préfère celui qui
    ressemble au nom de l'entreprise ou du site, puis le plus répété, puis le premier."""
    comptes = {}
    for scripts in (False, True):  # le code des scripts seulement pour un réseau absent de la page elle-même
        vus = {}
        for lien in _LIEN.findall(_clair(code, scripts)):
            trouve = _reseau(lien.rstrip(".,;&"))
            if trouve:
                vus.setdefault(trouve[0], collections.Counter())[trouve[1]] += 1
        comptes = {**vus, **comptes}
    noms = [n for n in noms if len(n) >= 4]
    def proche(adresse):
        profil = _colle(urllib.parse.unquote(adresse.split("/", 3)[3]))
        return max((min(len(n), len(profil)) for n in noms if n in profil or (len(profil) >= 4 and profil in n)), default=0)
    out = {}
    for reseau, c in comptes.items():  # max garde le premier à égalité
        out[reseau] = max(c, key=lambda a: (proche(a), "/in/" not in a, c[a]))
    return out


# ── Les autres pages du site ──────────────────────────────────────────────────
_UTILES = [re.compile(m, re.I) for m in (
    r"contact|kontakt|contatt",
    r"mentions|l[ée]gal|impressum|disclaimer|juridi|confidential|privacy|voorwaarden|\bcg[uv]\b",
    r"propos|qui[- ]sommes|about|over[- ]?ons|wie[- ](?:zijn|we)|[ée]quipe|\bteam\b|uber[- ]uns",
    r"r[ée]serv|booking|rendez-?vous|\brdv\b|afspraak")]


def _pages_utiles(code, adresse):
    """Contact d'abord, puis mentions légales, à propos, réservation. Une par genre. Sans lien « contact », on essaie /contact."""
    racine = solutions.root_domain(urllib.parse.urlsplit(adresse).hostname or "")
    liens = []
    for m in re.finditer(r"<a\s[^>]{0,3000}?href\s*=\s*[\"']?([^\"'\s>]{1,1000})[^>]{0,3000}>(.{0,300}?)</a>", code, re.I | re.S):
        try:
            plein = urllib.parse.urldefrag(urllib.parse.urljoin(adresse, _html.unescape(m[1])))[0]
            hote = urllib.parse.urlsplit(plein).hostname or ""
        except ValueError:
            continue
        if plein.startswith(("http://", "https://")) and solutions.root_domain(hote) == racine and not re.search(r"\.(?:pdf|jpe?g|png|webp|docx?|zip)$", plein, re.I):
            liens.append((plein, urllib.parse.urlsplit(plein).path + " " + re.sub(r"<[^>]{0,2000}>", " ", m[2])))
    out = []
    for i, motif in enumerate(_UTILES):
        out.append(next((l for l, t in liens if motif.search(t) and l not in out), None if i else urllib.parse.urljoin(adresse, "/contact")))
    return [l for l in out if l]


# ── Est-ce bien son site ? ────────────────────────────────────────────────────
def _mots(texte, mini=4):
    sans = "".join(c for c in unicodedata.normalize("NFKD", texte or "") if not unicodedata.combining(c)).lower()
    return [m for m in re.findall(r"[a-z0-9]+", sans) if len(m) >= mini]


def _annuaire(adresse, ligne):
    """La fiche d'un annuaire : …/restaurants/belgique/namur/chez-lea, sur un domaine qui ne porte pas son nom."""
    u, titre = urllib.parse.urlsplit(adresse), _colle(ligne.get("title"))
    pas = [_colle(p) for p in u.path.split("/") if p]
    domaine = _colle(u.hostname)
    return len(pas) >= 3 and len(titre) >= 4 and titre in pas[-1] and not any(m in domaine for m in _mots(ligne.get("title")))


def _le_sien(pages, ligne):
    """Faux seulement si un texte assez long ne contient ni son téléphone, ni un mot de son métier, de son nom ou de sa ville."""
    texte = " ".join(solutions.visible_text(p.html) for p in pages)
    if len(texte) < 600:
        return True
    brut = " ".join(p.adresse + " " + " ".join(re.findall(r"<title.{0,300}|<meta[^>]{0,500}|href=[\"']tel:[^\"']{0,40}", p.html, re.I | re.S)) for p in pages) + " " + texte
    chiffres, telephone = re.sub(r"[\s./()\-\u00a0]", "", brut), re.sub(r"\D", "", ligne.get("phone") or "")[-8:]
    if len(telephone) == 8 and telephone in chiffres:
        return True
    adresse = (ligne.get("address") or "").split(",")
    lieu = " ".join(adresse[1:-1] or adresse)  # sans la rue ni le pays
    connus = [m for m in _mots(ligne.get("title")) if m not in ("chez", "avec", "pour", "dans", "voor", "with", "from")] + [m[:5] for m in _mots(ligne.get("category"))] + _mots(lieu)
    colle = " ".join(_mots(brut, 1))
    return not connus or any(m in colle for m in connus) or _colle(ligne.get("title")) in colle.replace(" ", "")


# ── Un site, du début à la fin ────────────────────────────────────────────────
def _accueil(adresse, page):
    """La page d'accueil et « connexion sécurisée ou non »."""
    vers_https = "https:" + adresse[5:] if adresse.lower().startswith("http:") else adresse
    p = page(vers_https)
    if vers_https != adresse and not p.html:  # la fiche dit http : https ne marche pas, ou pas pour cette page
        essai = page(adresse)
        p = essai if essai.html or essai.code or _ailleurs(essai.adresse) else p
    if p.code in (404, 410) and urllib.parse.urlsplit(p.adresse).path.strip("/"):
        p = page(urllib.parse.urljoin(p.adresse, "/"))
    m = re.search(r"<meta[^>]{0,200}http-equiv\s*=\s*[\"']?refresh[^>]{0,200}?content\s*=\s*[\"']?\s*(\d{1,3})\s*[;,]\s*(?:url\s*=\s*)?[\"']?([^\"'>\s]{1,1000})", p.html, re.I)
    if m and int(m[1]) <= 10:
        suite = urllib.parse.urljoin(p.adresse, _html.unescape(m[2]))
        if suite.rstrip("/") != p.adresse.rstrip("/"):
            suivie = page(suite)
            p = suivie if suivie.html or _ailleurs(suivie.adresse) else p
    # Lu en http seulement : encore faut-il que https ne réponde vraiment pas
    return p, p.adresse.startswith("https:") or page("https:" + p.adresse[5:]).code not in (None, solutions.BAD_CERT, solutions.CLOSED)


def _lire_site(adresse, lignes, page):
    """Lit un site et remplit les lignes de toutes les fiches qui y mènent. Rend True s'il n'a pas répondu."""
    fin = time.monotonic() + DELAI_SITE
    accueil, sur = _accueil(adresse, page)
    if _ailleurs(accueil.adresse):  # le nom de domaine ne fait que renvoyer vers une page Facebook, une plateforme…
        for ligne in lignes:
            _sans_site(ligne, accueil.adresse)
        return False
    code, hote = accueil.html, urllib.parse.urlsplit(accueil.adresse).hostname or ""
    noms = [_colle(solutions.root_domain(hote).split(".")[0])] + [_colle(l.get("title")) for l in lignes]
    lues, outils, emails, reseaux = [accueil], solutions.find_solutions(code, accueil.adresse), {}, {}

    def recolter(p):
        for e in _emails(p.html, hote):
            ailleurs = solutions.root_domain(e.rpartition("@")[2]) != solutions.root_domain(hote)
            if not ailleurs or _BOITES.search(e) or not _LEGALE.search(urllib.parse.urlsplit(p.adresse).path):
                emails.setdefault(e, ailleurs)
        for r, lien in _reseaux(p.html, noms).items():
            reseaux.setdefault(r, lien)

    def ouvrir(lien):
        """Une autre page du site, si elle n'est pas déjà lue et s'il reste du temps."""
        if time.monotonic() > fin or any(lien.rstrip("/") == p.adresse.rstrip("/") for p in lues):
            return None
        p = page(lien)
        if not p.html or any(p.adresse.rstrip("/") == q.adresse.rstrip("/") for q in lues) or _ailleurs(p.adresse):
            return None
        lues.append(p)
        recolter(p)
        return p

    if code:
        recolter(accueil)
        for lien in solutions.action_links(code, accueil.adresse):
            p = ouvrir(lien)
            for k, v in (solutions.find_solutions(p.html, p.adresse, "autre page du site") if p else {}).items():
                outils.setdefault(k, v)
        for numero in solutions.gtm_ids(code):
            js = page("https://www.googletagmanager.com/gtm.js?id=" + numero, ("application/javascript", "text/javascript", "application/x-javascript"))
            for k, v in solutions.find_in_gtm(js.html).items():
                outils.setdefault(k, v)
        for lien in _pages_utiles(code, accueil.adresse)[:AUTRES_PAGES]:
            if emails and reseaux.get("instagram") and reseaux.get("facebook"):
                break
            ouvrir(lien)
        if any(solutions.booking_page(p.html) for p in lues):
            outils.setdefault(("reservation", solutions.OWN_PAGE), "bouton du site")
    trouves = ", ".join(sorted(emails, key=emails.get)[:3])
    for ligne in lignes:
        sien = _le_sien(lues, ligne) and not _annuaire(ligne["website"], ligne)
        etat = solutions.site_status(ligne["website"], code, accueil.code, theirs=sien)
        lu = bool(code) and sien
        ligne["emails"] = trouves if lu else ""
        ligne.update({r: reseaux.get(r, "") if lu else "" for r in RESEAUX})
        ensemble = {**(outils if lu else {}), **solutions.from_listing(ligne)}
        ligne.update(solutions.as_columns(etat, solutions.one_booking(ensemble), solutions.weak_points(code, sur) if lu else ()))
    return not code and accueil.code in (None, solutions.CLOSED)


def _sans_site(ligne, adresse):
    """Pas de site à lui : rien du tout, une page de réseau social ou une page de plateforme."""
    ligne.update(dict.fromkeys(["emails"] + RESEAUX, ""))
    profil = _reseau(adresse) if adresse else None
    if profil:
        ligne[profil[0]] = profil[1]
    etat = solutions.site_status(adresse, "", social=bool(adresse and _domaine_social(adresse)))
    outils = {**(solutions.from_platform(adresse) if adresse else {}), **solutions.from_listing(ligne)}
    ligne.update(solutions.as_columns(etat, solutions.one_booking(outils)))


def _non_lu(ligne):
    """Toutes les colonnes, vides : on ne sait rien de ce site."""
    ligne.update(dict.fromkeys(["emails"] + RESEAUX, ""), **solutions.as_columns("", solutions.from_listing(ligne)))


def _passe(groupes, combien, dire):
    """Lit les sites, combien à la fois. Rend ceux qui n'ont pas répondu."""
    page, muets, faits = _Lecteur(), [], 0
    fils = concurrent.futures.ThreadPoolExecutor(combien)
    try:
        restent = {fils.submit(_lire_site, *groupe, page): groupe for groupe in groupes}
        while restent:  # par petits délais : Windows n'entend pas Ctrl+C pendant une attente
            finis, _ = concurrent.futures.wait(restent, 0.5, concurrent.futures.FIRST_COMPLETED)
            for tache in finis:
                groupe = restent.pop(tache)
                if tache.exception():  # imprévu : ce site reste « non lu »
                    for ligne in groupe[1]:
                        _non_lu(ligne)
                elif tache.result():
                    muets.append(groupe)
                faits += 1
                if faits % 10 == 0 or not restent:
                    dire(f"Sites lus : {faits} sur {len(groupes)}")
    finally:
        page.fini = True
        fils.shutdown(wait=False, cancel_futures=True)
    return muets


def lire(lignes, dire=print):
    """Remplit chaque ligne, sur place. Une erreur sur un site ne touche que lui."""
    groupes = {}
    for ligne in lignes:
        adresse = (ligne.setdefault("website", "") or "").strip()
        if adresse and "//" not in adresse:
            adresse = "http://" + adresse
        if not adresse or _ailleurs(adresse):
            _sans_site(ligne, adresse)
        else:
            _non_lu(ligne)
            groupes.setdefault(re.sub(r"^https?://(?:www\.)?|/+$", "", adresse, flags=re.I), (adresse, []))[1].append(ligne)
    muets = _passe(list(groupes.values()), ENSEMBLE, dire)
    if muets:  # au calme, avant d'écrire qu'un site est inaccessible
        dire(f"{len(muets)} site(s) sans réponse : second essai")
        muets = _passe(muets, 4, dire)
    if len(muets) >= 4 and len(muets) * 4 > len(groupes):  # autant à la fois : c'est la connexion d'ici, pas leurs sites
        dire(f"{len(muets)} sites sans réponse : connexion trop lente ou coupée, leur état n'est pas noté. Relancez plus tard.")
        for ligne in (l for _, liste in muets for l in liste):
            _non_lu(ligne)
