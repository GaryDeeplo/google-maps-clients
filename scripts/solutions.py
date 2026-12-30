#!/usr/bin/env python3
"""Which tools a business already uses, read from its own website, and whether it has a website at all.

    find_solutions(html, url)  -> {(category, name): proof}   for one page
    site_status(row, html, …)  -> "site actif", "pas de site", …

The catalogue is scripts/solutions.json: add a tool there, no code to change. Only technical traces
count (a script, an iframe, a form, a file path, the generator tag, a Google Tag Manager tag), never
a tool's name in the page's text. A plain link counts only for tools people reach through a link
(booking, delivery). Standard library only, no network: scripts/scrape.py fetches the pages.
"""
import datetime, functools, html as _html, json, os, re, urllib.parse

CATALOGUE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "solutions.json")
NONE = "non détecté"  # the site was read and shows no such tool; a blank cell means "not known"

# Website status, the first column. Only NO_SITE, SOCIAL and PLATFORM mean "no website of its own".
NO_SITE, SOCIAL, PLATFORM = "pas de site", "réseau social seulement", "fiche sur une plateforme seulement"
ACTIVE, EMPTY, DOWN = "site actif", "site vide ou en construction", "site inaccessible"
BLOCKED, FOREIGN = "site non lisible par le robot", "site à vérifier (peut-être pas le sien)"
INSECURE = "certificat de sécurité invalide"  # browsers show a warning instead of the site
BAD_CERT, CLOSED = "cert", "closed"  # what scrape.py passes to site_status for a failed TLS connection
WITHOUT_SITE = (NO_SITE, SOCIAL, PLATFORM)
UNKNOWN = (DOWN, BLOCKED, FOREIGN, INSECURE, "")  # nothing can be said about the tools in use


@functools.lru_cache(maxsize=1)
def catalogue():
    """The catalogue, compiled: host lookups for resources and links, then paths, generators and regexes."""
    with open(CATALOGUE, encoding="utf-8") as f:
        raw = json.load(f)
    c = {"hosts": {}, "links": {}, "paths": [], "generators": [], "code": [], "gtm": {},
         "platforms": tuple(raw["plateformes"]["domaines"]), "categories": list(raw["categories"])}
    for cat, tools in raw["categories"].items():
        for name, sig in tools.items():
            key = (cat, name)
            for kind, places in (("charge", ("hosts",)), ("lien", ("hosts", "links"))):
                for entry in sig.get(kind, ()):
                    host, _, path = entry.lower().partition("/")
                    for place in places:
                        c[place].setdefault(host, []).append((key, "/" + path if path else "", entry))
            c["paths"] += [(key, p.lower()) for p in sig.get("chemin", ())]
            c["generators"] += [(key, g.lower()) for g in sig.get("generateur", ())]
            c["code"] += [(key, re.compile(rx, re.I)) for rx in sig.get("code", ())]
            for tag in sig.get("gtm", ()):
                c["gtm"].setdefault(tag, []).append(key)
    return c


def categories():
    return catalogue()["categories"]


FIELDS = ["statut_site", "points_site"] + categories() + ["solutions_preuves"]

_COMMENT = re.compile(r"<!--.{0,100000}?-->", re.S)
_ANCHOR = re.compile(r"<a\s[^>]{0,5000}>", re.I)
# <link> tags that only announce or describe a host: the page loads nothing from it.
_PASSIVE = re.compile(r"<link\b(?=[^>]{0,2000}\brel\s*=\s*[\"']?[^\"'>]*\b(?:dns-prefetch|preconnect|canonical|alternate|"
                      r"profile|author|me|shortlink|pingback|EditURI)\b)[^>]{0,2000}>", re.I)
_LD_JSON = re.compile(r"<script[^>]{0,500}application/ld\+json[^>]{0,500}>.{0,200000}?</script>", re.I | re.S)
_GENERATOR = re.compile(r"<meta\b(?=[^>]{0,500}\bname\s*=\s*[\"']?generator\b)[^>]{0,500}?\bcontent\s*=\s*[\"']([^\"'>]{1,200})", re.I)
_URL = re.compile(r"(?:https?:)?//([a-z0-9-]+(?:\.[a-z0-9-]+)+)(?::\d+)?(/[^\s\"'<>\\)]{0,300})?", re.I)
_HREF = re.compile(r"\bhref\s*=\s*[\"']?([^\"'\s>]{1,2000})", re.I)
_TAGS = re.compile(r"<(script|style|noscript)\b[^>]{0,1000}>.{0,400000}?</\1>|<[^>]{0,2000}>", re.I | re.S)


def _plain(code):
    """The page with the escapes of inline JSON and scripts undone, so one form of each URL is searched."""
    return (code or "").replace("\\/", "/").replace("\\u002F", "/").replace("\\u002f", "/").replace("&amp;", "&") \
        .replace("&#038;", "&").replace("\\u003c", "<").replace("\\u003C", "<").replace("\\u0026", "&").replace('\\"', '"')


def root_domain(host):
    """The registered domain, near enough to tell the site's own files (cdn.acme.be) from another site's."""
    parts = host.lower().split(".")
    return ".".join(parts[-3:] if len(parts) > 2 and parts[-2] in ("co", "com", "org", "net") else parts[-2:])


def _lookup(table, text, out, where):
    for m in _URL.finditer(text):
        labels, path = m.group(1).lower().split("."), (m.group(2) or "").lower()
        for i in range(len(labels) - 1):
            for key, prefix, entry in table.get(".".join(labels[i:]), ()):
                # "facebook.com/tr" is the pixel, "facebook.com/trio" a page: the path must end there
                if not prefix or (path.startswith(prefix) and not path[len(prefix):len(prefix) + 1].isalnum()):
                    out.setdefault(key, f"{entry} ({where})")


def find_solutions(html, url="", where="accueil"):
    """{(category, tool): proof} for one page. The proof is the catalogue's own domain or path, never
    text taken from the page."""
    c, out = catalogue(), {}
    page = _LD_JSON.sub(" ", _COMMENT.sub(" ", _plain(html)))
    if not page.strip():
        return out
    for g in _GENERATOR.findall(page):
        for key, start in c["generators"]:
            if g.strip().lower().startswith(start):
                out.setdefault(key, f"balise generator ({where})")
    anchors = " ".join(_ANCHOR.findall(page))
    _lookup(c["hosts"], _PASSIVE.sub(" ", _ANCHOR.sub(" ", page)), out, where)
    _lookup(c["links"], anchors, out, "lien, " + where)
    # Paths count on the site's own files only: a PDF on a Drupal site elsewhere says nothing here.
    root = root_domain(urllib.parse.urlsplit(url if "//" in url else "//" + url).hostname or "")
    own = _URL.sub(lambda m: m.group(0) if root_domain(m.group(1)) == root else " ", page).lower()
    for key, path in c["paths"]:
        if key not in out and path in own:
            out[key] = f"{path} ({where})"
    for key, rx in c["code"]:
        if key not in out and rx.search(page):
            out[key] = f"code de la page ({where})"
    return out


# ── Google Tag Manager: many tools are loaded from the container, so the page itself never names them ──
_GTM_ID = re.compile(r"\bGTM-[A-Z0-9]{5,9}\b")

def gtm_ids(html):
    return list(dict.fromkeys(_GTM_ID.findall(html or "")))[:2]

def find_in_gtm(js):
    """The tools set up in a public Tag Manager container. Only its data is read: the library code
    after it names every Google product, used or not."""
    c, out = catalogue(), {}
    start = (js or "").find('"resource"')
    if start < 0:
        return out
    end = js.find("\n};", start)
    data = _plain(js[start:end if end > 0 else len(js)])
    _lookup(c["hosts"], data, out, "Tag Manager")
    for key, rx in c["code"]:
        if key not in out and rx.search(data):
            out[key] = "code (Tag Manager)"
    for tag in set(re.findall(r'"function":"(__[a-z0-9_]+)"', data)):
        for key in c["gtm"].get(tag, ()):
            out.setdefault(key, f"balise {tag} (Tag Manager)")
    return out


# ── Which other pages to read: the booking, order or listings page often loads the tool, not the homepage ──
_ACTION = re.compile(r"r[ée]serv|booking|\bbook\b|rendez-?vous|\brdv\b|afspraak|commander|commande|bestel|\border\b|"
                     r"boutique|\bshop\b|webshop|[àa][ -]vendre|te-koop|nos-biens|\bbiens\b|annonces", re.I)
_FILE = re.compile(r"\.(?:pdf|jpe?g|png|webp|docx?|zip)(?:\?|$)", re.I)

def action_links(html, url, n=2):
    """Up to n same-site pages where a booking, order or listings tool is likely to load."""
    base = url if url.startswith(("http://", "https://")) else "http://" + url
    root, out = root_domain(urllib.parse.urlsplit(base).hostname or ""), []
    for m in re.finditer(r"<a\s[^>]{0,3000}>(.{0,300}?)</a>", html or "", re.I | re.S):
        href = _HREF.search(m.group(0))
        if not href or not _ACTION.search(href.group(1) + " " + _TAGS.sub(" ", m.group(1))):
            continue
        try:
            full = urllib.parse.urldefrag(urllib.parse.urljoin(base, _html.unescape(href.group(1))))[0]
            parts = urllib.parse.urlsplit(full)
        except ValueError:
            continue
        if parts.scheme in ("http", "https") and root_domain(parts.hostname or "") == root and not _FILE.search(full) \
                and full.rstrip("/") != base.rstrip("/") and full not in out:
            out.append(full)
        if len(out) == n:
            break
    return out


# ── Status ────────────────────────────────────────────────────────────────────
_PARKED = re.compile(r"\b(?:site|page|website)\b[^.!?|]{0,30}\b(?:en (?:cours de )?(?:construction|maintenance|refonte)|under (?:construction|maintenance))|"
                     r"^\W*(?:[^.!?|]{1,40}[|–—-]\W*)?(?:en construction|en maintenance|under construction|coming soon|bient[ôo]t (?:disponible|en ligne))|"
                     r"domain (?:name )?(?:is|may be) for sale|domaine est (?:à vendre|réservé)|buy this domain|domain parking|"
                     r"parked (?:domain|free)|welcome to nginx|apache2? (?:ubuntu |debian )?default page|index of /|"
                     r"default web ?site page|site (?:is )?suspended|account suspended|hier komt binnenkort|binnenkort online", re.I)
MIN_TEXT = 200  # under this many characters the page is built by script or is a robot check: nothing can be said to be missing

def visible_text(html):
    return " ".join(_html.unescape(_TAGS.sub(" ", _COMMENT.sub(" ", html or ""))).split())

def is_platform(url):
    host = (urllib.parse.urlsplit(url if "//" in url else "//" + url).hostname or "").lower()
    return any(host == p or host.endswith("." + p) for p in catalogue()["platforms"])

def from_platform(url):
    """The tool a platform page stands for: a business whose website is its Salonkee page books online."""
    out = {}
    _lookup(catalogue()["links"], url if "//" in url else "//" + url, out, "fiche utilisée comme site")
    return out

LISTING = "Lien de réservation sur la fiche Google"  # a booking page the catalogue does not know (often the site's own)

OWN_PAGE = "Page de réservation (outil non reconnu)"
NOT_TOOLS = (LISTING, OWN_PAGE)  # they say "bookings are taken online, or may be", not which tool does it
_BOOK = re.compile(r"r[ée]serv(?:er|ez|ation|eren|eer|atie)|booking|\bbook (?:a|now|your)\b|rendez-?vous|\brdv\b|afspraak", re.I)
_CLICK = re.compile(r"<(a|button)\b[^>]{0,3000}>(.{0,400}?)</\1>", re.I | re.S)

def booking_page(html):
    """True when the page has a "réserver" button or link that is not a phone number or an email address.
    It may open a form or only say "call us": enough never to claim that online booking is missing."""
    for m in _CLICK.finditer(_COMMENT.sub(" ", html or "")):
        href = (_HREF.search(m.group(0)) or ("", ""))[1]
        if not href.lower().startswith(("tel:", "mailto:")) and _BOOK.search(_TAGS.sub(" ", m.group(2)) + " " + href):
            return True
    return False

def _links(cell):
    """The links of a raw reservations / order_online cell: a JSON list of {link, source}."""
    try:
        items = json.loads(cell) if isinstance(cell, str) else cell
    except ValueError:
        return []
    return [i["link"] for i in items if isinstance(i, dict) and isinstance(i.get("link"), str)] if isinstance(items, list) else []

def from_listing(row):
    """The booking and delivery tools the Google listing itself links to: seen even when the website hides
    them behind JavaScript, or when there is no website. An unknown order link proves nothing (banks have one)."""
    out = {}
    for column, cat in (("reservations", "reservation"), ("order_online", "commande_livraison")):
        for link in _links(row.get(column)):
            found = {}
            _lookup(catalogue()["links"], link, found, "fiche Google")
            found = {k: v for k, v in found.items() if k[0] == cat}
            if not found and cat == "reservation" and link.startswith(("http://", "https://")):
                found = {(cat, LISTING): "fiche Google"}
            for k, v in found.items():
                out.setdefault(k, v)
    return one_booking(out)

def one_booking(found):
    """found without the vague booking entries when a real tool is there, or when one vague entry is enough."""
    names = [n for c, n in found if c == "reservation"]
    drop = NOT_TOOLS if set(names) - set(NOT_TOOLS) else (OWN_PAGE,) if LISTING in names else ()
    return {k: v for k, v in found.items() if k[0] != "reservation" or k[1] not in drop}

# ── What visibly dates or weakens a website that works ──
NOT_MOBILE, NOT_SECURE, OLD = "pas adapté au téléphone", "sans connexion sécurisée", "copyright"
_VIEWPORT = re.compile(r"<meta\b(?=[^>]{0,500}\bname\s*=\s*[\"']?viewport\b)", re.I)
_COPYRIGHT = re.compile(r"(?:©|\(c\)|copyright)[^.|]{0,60}?\b((?:19|20)\d\d)\b(?:\s*[-–/]\s*((?:19|20)\d\d)\b)?", re.I)

def weak_points(html, secure=True, year=None):
    """["pas adapté au téléphone", "copyright 2018", …]: facts anyone can check by opening the site. The
    year counts only when nothing on the page is from this year or last year."""
    year = year or datetime.date.today().year
    text, out = visible_text(html), []
    if html and not _VIEWPORT.search(html):
        out.append(NOT_MOBILE)
    if not secure:
        out.append(NOT_SECURE)
    years = [int(y) for m in _COPYRIGHT.findall(text[-400:]) for y in m if y]  # the footer, not a photo credit
    if years and max(years) <= year - 4 and not re.search(rf"\b(?:{year}|{year - 1})\b", text):
        out.append(f"{OLD} {max(years)}")
    return out

def site_status(website, html, code=None, social=False, theirs=True):
    """code: the HTTP status of the failed fetch, None when the server never answered."""
    if not website:
        return NO_SITE
    if social:
        return SOCIAL
    if is_platform(website):
        return PLATFORM
    if not html:  # it answers but turns robots away: the site exists, so never call it down
        return INSECURE if code == BAD_CERT else BLOCKED if code in (CLOSED, 401, 403, 405, 406, 409, 418, 429, 503) else DOWN
    if not theirs:
        return FOREIGN
    text = visible_text(html)
    if len(text) < 600 and _PARKED.search(text):
        return EMPTY
    return ACTIVE if len(text) >= MIN_TEXT else BLOCKED


def as_columns(status, found, points=()):
    """The row's columns. Blank when nothing is known (no website, or one that could not be read)."""
    row = dict.fromkeys(FIELDS, "")
    row["statut_site"] = status
    row["points_site"] = ", ".join(points) or (NONE if status == ACTIVE else "")
    blank = "" if status in WITHOUT_SITE or status in UNKNOWN else NONE
    for cat in categories():
        row[cat] = ", ".join(name for c, name in found if c == cat) or blank
    row["solutions_preuves"] = " ; ".join(f"{name} : {proof}" for (_, name), proof in found.items())
    return row


# ── Filters ───────────────────────────────────────────────────────────────────
def known(term):
    """The columns or tools a --with / --without value names: a category ("reservation") or a tool ("Calendly")."""
    t = term.strip().lower()
    cats = [c for c in categories() if c == t]
    return cats or [name for c, name in _tools() if name.lower() == t]

@functools.lru_cache(maxsize=1)
def _tools():
    with open(CATALOGUE, encoding="utf-8") as f:
        return [(c, n) for c, tools in json.load(f)["categories"].items() for n in tools]

def tool_names():
    return {n for _, n in _tools()}

def uses(row, term):
    t = term.strip().lower()
    if t in categories():
        return row.get(t) not in ("", None, NONE)
    return any(t == x.strip().lower() for c in categories() for x in (row.get(c) or "").split(","))

def keep(row, with_, without):
    """--with drops rows where the tool was not seen. --without keeps only rows where its absence is
    known: a site that could not be read is dropped, a business with no website is kept."""
    if any(not uses(row, t) for t in with_ or ()):
        return False
    return not without or ((row.get("statut_site") or "") not in UNKNOWN and not any(uses(row, t) for t in without))
