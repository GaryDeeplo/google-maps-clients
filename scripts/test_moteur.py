#!/usr/bin/env python3
"""Tests du moteur, hors ligne : aucun appel à Google ni à un vrai site.

    python scripts/test_moteur.py

Un petit serveur local joue Google Maps et les sites des entreprises (toutes inventées). Les tests qui ouvrent un
navigateur sont sautés s'il n'y en a pas sur l'ordinateur.
"""
import glob, gzip, http.server, json, os, re, socket, subprocess, sys, tempfile, threading, time, unittest, urllib.parse
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import carte, listes, navigateur, sites, solutions  # noqa: E402

try:
    navigateur.trouver()
    SANS_CHROME = False
except navigateur.Absent:
    SANS_CHROME = True

PAGES = {}   # (hôte, chemin) ou chemin -> page (texte, ou fonction qui reçoit la requête)
VUES = []    # (hôte, chemin) demandés


class Serveur(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        hote, chemin = self.headers["Host"].split(":")[0], self.path
        VUES.append((hote, chemin))
        page = PAGES.get((hote, chemin), PAGES.get(chemin.split("?")[0]))
        if callable(page):
            return page(self)
        self.repondre(page or "", 200 if page is not None else 404)

    def repondre(self, corps, code=200, **entetes):
        corps = corps if isinstance(corps, bytes) else corps.encode()
        self.send_response(code)
        for k, v in {"Content-Type": "text/html; charset=utf-8", "Content-Length": len(corps), **{k.replace("_", "-"): v for k, v in entetes.items()}}.items():
            self.send_header(k, str(v))
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *_):
        pass


class Local(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, *_):  # un client parti trop tôt n'est pas une erreur ici
        pass


SERVEUR = Local(("127.0.0.1", 0), Serveur)
threading.Thread(target=SERVEUR.serve_forever, daemon=True).start()
PORT = SERVEUR.server_port


def renvoi(vers, code=302):
    return lambda s: s.repondre("", code, Location=vers)


# ── Google Maps, en miniature ─────────────────────────────────────────────────
def identifiant(n):
    return f"0x47c1{n:012x}:0x{n + 1:x}"


def adresse_fiche(n, nom="Fiche"):
    return f"/maps/place/{urllib.parse.quote_plus(nom)}/data=!4m7!3m6!1s{identifiant(n)}!8m2!3d50.46{n:02d}!4d4.86!16s?authuser=0"


def fiche(nom, n, haut="", bas="", rue="Rue X 1, 5000 Namur, Belgique"):
    """La structure d'une fiche, avec en bas une entreprise voisine dont rien ne doit être repris."""
    PAGES[f"/maps/place/{urllib.parse.quote_plus(nom)}/data=!4m2!3m1!1s{identifiant(n)}"] = f"""<div role=main><h1>{nom}</h1>{haut}
      <div role=tablist><button role=tab>Présentation</button></div>
      <div role=region><button data-item-id=address><span>\ue0c8</span><div>{rue}</div></button>{bas}</div>
      <h2>Lieux similaires</h2><div role=article><a href="{adresse_fiche(99, 'Voisine')}">Voisine</a>
      <span role=img aria-label="1,1 étoile"></span><span>(999)</span><button jsaction="x.category">Banque</button>
      <a href="https://www.google.com/maps/reserve/v/voisine"><span>\ue878</span>Réserver</a></div></div>"""


def liste(numeros, fin=True, annonces=()):
    cartes = "".join(f'<div role=article style="height:300px"><a href="{adresse_fiche(n)}">x</a>'
                     + ('<button data-url="https://adssettings.google.com/aboutthisad?x"></button>' if n in annonces else "") + "</div>" for n in numeros)
    return f'<div role=main><div role=feed style="height:600px;overflow:auto">{cartes}{"<p>Fin de la liste.</p>" if fin else ""}</div></div>'


NOTE = '<span><span aria-hidden=true>4,6</span><span role=img aria-label="4,6&nbsp;étoiles "></span></span>'


@unittest.skipIf(SANS_CHROME, "aucun navigateur")
class Carte(unittest.TestCase):
    def setUp(self):
        PAGES.clear()
        del VUES[:]
        self.enterContext(mock.patch.object(carte, "GOOGLE", f"http://127.0.0.1:{PORT}")) if hasattr(self, "enterContext") else self._ancien()

    def _ancien(self):  # avant Python 3.11
        p = mock.patch.object(carte, "GOOGLE", f"http://127.0.0.1:{PORT}")
        p.start()
        self.addCleanup(p.stop)

    def chercher(self, *mots, profondeur=1):
        return carte.chercher(list(mots), "Namur", "be", "fr", profondeur, dire=self.dits.append)

    dits = []

    def test_liste_complete(self):
        """Consentement refusé, annonce écartée, doublon entre deux recherches, champs lus dans la bonne fiche."""
        accord = """<form action="/accepte"><input name=set_sc value=true><input name=set_aps value=true><input name=set_eom value=false><button>Tout accepter</button></form>
                    <form action="/refuse"><input name=set_eom value=true><button>Tout refuser</button></form>"""
        vus = []
        PAGES["/maps/search/restaurant+Namur+Belgique"] = lambda s: s.repondre(accord if not vus else liste([1, 2, 3, 4], annonces=[4]))
        PAGES["/accepte"] = lambda s: vus.append("accepte")
        PAGES["/refuse"] = lambda s: (vus.append("refuse"), s.repondre("", 302, Location="/maps/search/restaurant+Namur+Belgique"))
        PAGES["/maps/search/pizzeria+Namur+Belgique"] = liste([2, 5, 6])
        fiche("Fiche", 1, NOTE + "<span>(1\u202f240)</span><button jsaction='pane.category'>Restaurant</button>"
              "<a href='https://www.google.com/maps/reserve/v/dine/c/abc?source=pa'><span>\ue878</span>Réserver une table</a>",
              "<button data-item-id=oh><span>\ue8b5</span><div>Ouvert · Ferme à 23:00</div><p>Voir plus d'horaires</p></button>"
              "<a data-item-id=authority href='http://chez-lea.example/'><div>chez-lea.example</div></a>"
              "<button data-item-id='phone:tel:+3281000000'><span>\ue0b0</span><div>+32 81 00 00 00</div></button>"
              "<a data-item-id='action:1' href='https://resa.example/lea?x=1'><span>\ue878</span><div>Trouver une table</div></a>"
              "<a data-item-id='action:4' href='https://livraison.example/lea'><span>\uea74</span><div>Commander</div></a>")
        fiche("Fiche", 2, NOTE + "<span><span>Hôtel 3 étoiles</span><span>·</span></span>")
        fiche("Fiche", 3, NOTE, "<div jsaction='pane.openhours.x.dropdown'><span>\ue86b</span><div>Définitivement fermé</div></div>")
        fiche("Fiche", 5, "<span>Aucun avis</span>", rue="Rue de Namur 1, 1000 Bruxelles, Belgique")  # trop loin, malgré sa rue
        fiche("Fiche", 6, rue="Rue X 1, 59000 Lille, France")
        with mock.patch.object(carte, "RAYON", 0.35):  # la fiche 5 est à 200 m du centre de ce test
            lignes, remarques = self.chercher("restaurant", "pizzeria")
        self.assertEqual(vus, ["refuse"])
        self.assertEqual([l["title"] for l in lignes[:3]], ["Fiche"] * 3)
        lea, hotel, ferme = lignes[:3]
        self.assertEqual({k: lea[k] for k in ("category", "address", "phone", "website", "review_count", "review_rating", "status")},
                         {"category": "Restaurant", "address": "Rue X 1, 5000 Namur, Belgique", "phone": "+32 81 00 00 00", "website": "http://chez-lea.example/",
                          "review_count": "1240", "review_rating": "4.6", "status": "Ouvert · Ferme à 23:00"})
        self.assertEqual(json.loads(lea["reservations"]), [{"link": "https://resa.example/lea?x=1", "source": "resa.example"}])
        self.assertEqual(json.loads(lea["order_online"]), [{"link": "https://livraison.example/lea", "source": "livraison.example"}])
        self.assertEqual(hotel["category"], "Hôtel 3 étoiles")
        for champ in ("review_count", "phone", "website", "status", "reservations", "order_online"):
            self.assertEqual(hotel[champ], "", champ + " vient de la voisine")
        self.assertEqual((ferme["status"], ferme["category"]), ("Définitivement fermé", ""))
        self.assertEqual(len({l["place_id"] for l in lignes}), len(lignes))
        self.assertNotIn("Lille", " ".join(l["address"] for l in lignes))
        self.assertTrue(remarques)
        self.assertFalse(any("Fiche" in d for d in self.dits))

    def test_defilement_et_accord_inconnu(self):
        """La liste s'allonge quand on défile ; on s'arrête au nombre voulu."""
        PAGES["/maps/search/bar+Namur+Belgique"] = liste(range(1, 13), fin=False) + """<script>let n = 13; const f = document.querySelector('[role=feed]');
          f.onscroll = () => { if (n < 40 && f.scrollTop + f.clientHeight > f.scrollHeight - 5) for (let i = 0; i < 9; i++, n++) {
            const c = f.querySelector('[role=article]').cloneNode(true); c.querySelector('a').href = c.querySelector('a').href.replace(/!1s0x47c1[0-9a-f]+/, '!1s0x47c1' + n.toString(16).padStart(12, '0')); f.append(c); } }</script>"""
        with navigateur.Navigateur() as nav:
            onglet = nav.onglet()
            onglet.aller(carte.GOOGLE + "/maps/search/bar+Namur+Belgique")
            fiches, coupee = carte._lister(onglet, 20)
            self.assertEqual((len(fiches), coupee), (20, False))
            with mock.patch.object(carte, "PATIENCE", 1):  # la liste ne s'allonge plus, sans marque de fin
                fiches, coupee = carte._lister(onglet, 60)
            self.assertEqual((len(fiches) < 60, coupee), (True, True))
            # Une page d'accord sans bouton de refus reconnu : on n'appuie sur rien
            PAGES["/maps/search/un+Namur+Belgique"] = "<form action=/accepte><input name=set_eom value=false><input name=set_sc value=true><button>OK</button></form>"
            onglet.aller(carte.GOOGLE + "/maps/search/un+Namur+Belgique")
            with self.assertRaises(navigateur.Erreur):
                carte._attendre_liste(onglet)
        self.assertFalse(any(c.startswith("/accepte") for _, c in VUES))

    def test_liste_coupee(self):
        """Une liste qui cale avant la fin est annoncée, jamais présentée comme complète."""
        PAGES["/maps/search/cale+Namur+Belgique"] = liste([1], fin=False)
        fiche("Fiche", 1, NOTE)
        with mock.patch.object(carte, "PATIENCE", 1):
            lignes, remarques = self.chercher("cale")
        self.assertEqual(len(lignes), 1)
        self.assertIn("avant la fin de la liste", " ".join(remarques))

    def test_une_seule_fiche_puis_rien(self):
        PAGES["/maps/search/unique+Namur+Belgique"] = renvoi(adresse_fiche(7, "Seule"))
        PAGES[adresse_fiche(7, "Seule").split("?")[0]] = "<div role=main><h1>Seule</h1></div>"
        fiche("Seule", 7, NOTE)
        PAGES["/maps/search/rien+Namur+Belgique"] = "<div role=main>Google Maps ne trouve pas</div>"
        with mock.patch.object(carte._attendre_liste, "__defaults__", (0.7,)):
            lignes, remarques = self.chercher("unique", "rien")
        self.assertEqual([l["title"] for l in lignes], ["Seule"])
        self.assertIn("sans résultat", " ".join(remarques))

    def test_google_freine(self):
        """Au premier signe, on s'arrête et on rend ce qui est récolté."""
        PAGES["/maps/search/un+Namur+Belgique"] = liste([1])
        fiche("Fiche", 1, NOTE)
        PAGES["/maps/search/deux+Namur+Belgique"] = renvoi("/sorry/index?continue=x")
        PAGES["/sorry/index"] = "<form id=captcha-form></form>"
        PAGES["/maps/search/trois+Namur+Belgique"] = liste([2])
        with self.assertRaises(carte.Bloque) as c:
            self.chercher("un", "deux", "trois")
        self.assertEqual([l["place_id"] for l in c.exception.lignes], [carte._fiche(adresse_fiche(1))[2]])
        self.assertFalse(any("trois" in chemin for _, chemin in VUES))

    def test_freine_pendant_les_fiches(self):
        PAGES["/maps/search/un+Namur+Belgique"] = liste(range(1, 13))
        for n in range(1, 13):
            PAGES[f"/maps/place/Fiche/data=!4m2!3m1!1s{identifiant(n)}"] = lambda s: s.repondre("trop de demandes", 429)
        with self.assertRaises(carte.Bloque):
            self.chercher("un")
        self.assertLess(sum("/maps/place/" in c for _, c in VUES), 9)


class CarteSansNavigateur(unittest.TestCase):
    def test_place_id(self):
        f = carte._fiche("https://www.google.com/maps/place/A+B/@1,2,17z/data=!3m1!4b1!4m6!3m5!1s0x47c199129a2032cb:0x777d0ff4eca93ba9!8m2!3d50.1!4d4.2")
        self.assertEqual(f[1:], ("https://www.google.com/maps/place/A+B/data=!4m2!3m1!1s0x47c199129a2032cb:0x777d0ff4eca93ba9", "ChIJyzIgmhKZwUcRqTup7PQPfXc", 50.1, 4.2))
        self.assertIsNone(carte._fiche("https://www.google.com/maps/@50,4,12z"))

    def test_ville(self):
        self.assertTrue(carte._dans("Rue X 1, 4000 Liège, Belgique", "liege"))
        self.assertFalse(carte._dans("Chaussée de Namur 3, 5030 Gembloux, Belgique", "Namur"))
        l = lambda a, t="x": {"title": t, "address": a}
        loin, pres = (l("Rue X, 5500 Dinant, Belgique"), (50.26, 4.91)), (l("Rue X, 5020 Malonne, Belgique"), (50.44, 4.80))
        dedans, etranger, ville = (l("Rue X, 5000 Namur, Belgique"), (50.46, 4.86)), (l("Rue X, 5000 Namur, France"), (50.46, 4.86)), (l("Namur, Belgique", "Namur"), (50.46, 4.86))
        self.assertEqual(carte._garder([loin, dedans, pres, dedans, etranger, ville], "Namur")[0], [dedans[0], pres[0], dedans[0]])
        self.assertIn("autre endroit", carte._garder([loin], "Namur")[1][0])


# ── Le navigateur ─────────────────────────────────────────────────────────────
@unittest.skipIf(SANS_CHROME, "aucun navigateur")
class Chrome(unittest.TestCase):
    def test_menage_apres_mort_du_programme(self):
        code = f"import sys,time; sys.path.insert(0,{os.path.dirname(os.path.abspath(__file__))!r}); import navigateur\n" \
               "nav=navigateur.Navigateur().__enter__(); print(nav.profil,flush=True); time.sleep(60)"
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
        profil = p.stdout.readline().strip()
        self.assertTrue(os.path.isdir(profil))
        if os.name == "nt":  # le programme et tous ses enfants, comme le font les terminaux et les agents
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        p.kill()
        p.wait()
        p.stdout.close()
        fin = time.time() + 10
        while os.path.exists(profil) and time.time() < fin:
            time.sleep(0.1)
        self.assertFalse(os.path.exists(profil))

    def test_onglet_plante_et_delai(self):
        with self.assertRaises(KeyError), navigateur.Navigateur() as nav:
            profil = nav.profil
            self.assertTrue(os.path.isdir(profil))
            sain, malade = nav.onglet(), nav.onglet()
            with self.assertRaises(navigateur.Erreur):
                malade.evaluer("new Promise(() => {})", 0.2)  # ne répond jamais
            with self.assertRaises(navigateur.Erreur):
                malade.aller("chrome://crash", 10)
            malade.fermer()
            self.assertEqual(sain.evaluer("'é' + 1 + 1"), "é11")
            self.assertEqual(len(sain.evaluer("'x'.repeat(200000)")), 200000)
            raise KeyError  # une erreur en plein travail : le profil est effacé quand même
        self.assertFalse(os.path.exists(profil))

    def test_absent(self):
        with mock.patch.object(navigateur, "_candidats", lambda: ["/nulle/part"]), self.assertRaises(navigateur.Absent) as c:
            navigateur.Navigateur()
        self.assertIn("Installez Chrome, Edge ou Brave", str(c.exception))


# ── Les sites ─────────────────────────────────────────────────────────────────
LONG = "<html><head><meta name=viewport content=x></head><body><h1>Chez Léa, restaurant à Namur</h1>" + "<p>Une cuisine de saison, au calme.</p>" * 20


def ligne(site, **autres):
    return dict({"title": "Chez Léa", "category": "Restaurant", "address": "Rue X 1, 5000 Namur, Belgique", "phone": "+32 81 00 00 00", "website": site,
                 "reservations": "", "order_online": ""}, **autres)


class Sites(unittest.TestCase):
    """Tous les noms mènent au serveur local ; seuls les noms en « sur- » répondent en https."""
    def setUp(self):
        PAGES.clear()
        del VUES[:]
        def connecter(hote, port, fin):
            if hote.startswith("mort") or (port == 443 and not hote.startswith("sur-")):
                raise sites._Echec
            return socket.create_connection(("127.0.0.1", PORT), 2)
        for quoi, par in (("_connecter", connecter), ("_chiffrer", lambda prise, hote: prise)):
            p = mock.patch.object(sites, quoi, par)
            p.start()
            self.addCleanup(p.stop)

    def lire(self, *lignes):
        lignes = [ligne(l) if isinstance(l, str) else l for l in lignes]
        sites.lire(lignes, dire=lambda t: self.assertRegex(t, r"^(Sites lus : \d+ sur \d+$|\d+ sites?(\(s\))? sans réponse)"))
        return lignes if len(lignes) > 1 else lignes[0]

    def test_site_complet(self):
        PAGES[("sur-lea.example.be", "/")] = LONG + """<a href="/contact">Contact</a><a href="/resa">Réserver</a>
          <a href="//www.facebook.com/chezlea.namur/">f</a><a href="https://www.facebook.com/sharer/sharer.php?u=x">Partager</a><script>x="GTM-ABC1234"</script>"""
        PAGES[("sur-lea.example.be", "/contact")] = LONG + 'info@sur-lea.example.be <script type="application/ld+json">{"sameAs":["https:\\/\\/instagram.com\\/chez_lea\\/"]}</script>'
        PAGES[("sur-lea.example.be", "/resa")] = LONG + '<iframe src="https://bookings.zenchef.com/results?rid=1"></iframe>'
        with mock.patch.object(sites, "_FAUX_DOMAINES", re.compile("jamais")):
            r = self.lire("http://sur-lea.example.be/")
        self.assertEqual((r["emails"], r["instagram"], r["facebook"], r["tiktok"]),
                         ("info@sur-lea.example.be", "https://www.instagram.com/chez_lea/", "https://www.facebook.com/chezlea.namur", ""))
        self.assertEqual((r["statut_site"], r["reservation"], r["points_site"]), (solutions.ACTIVE, "Zenchef", solutions.NONE))
        self.assertEqual(len(VUES), len(set(VUES)), "une page a été lue deux fois")

    def test_page_legale(self):
        """L'agence web citée dans les mentions légales n'est pas l'entreprise."""
        PAGES[("lea.example.be", "/")] = LONG + '<a href="/mentions-legales">Mentions légales</a>'
        PAGES[("lea.example.be", "/mentions-legales")] = LONG + "Éditeur du site : bonjour@agence-zz.be. Restaurant : chezlea.zz@gmail.com"
        self.assertEqual(self.lire("http://lea.example.be/")["emails"], "chezlea.zz@gmail.com")

    def test_sans_https(self):
        PAGES[("lea.example.be", "/")] = LONG
        self.assertIn(solutions.NOT_SECURE, self.lire("http://lea.example.be/")["points_site"])
        PAGES[("sur-lea.example.be", "/")] = LONG
        self.assertNotIn(solutions.NOT_SECURE, self.lire("http://sur-lea.example.be/")["points_site"])

    def test_pas_un_site_a_lui(self):
        rien, fb, insta, tree, renvoye = self.lire("", "https://m.facebook.com/chezlea?x=1", "instagram.com/chez.lea", "https://linktr.ee/chezlea", "http://renvoi.example.be/") \
            if not PAGES.update({("renvoi.example.be", "/"): renvoi("https://www.facebook.com/profile.php?id=100012345678")}) else None
        self.assertEqual([l["statut_site"] for l in (rien, fb, insta, tree, renvoye)],
                         [solutions.NO_SITE, solutions.SOCIAL, solutions.SOCIAL, solutions.PLATFORM, solutions.SOCIAL])
        self.assertEqual((fb["facebook"], insta["instagram"], renvoye["facebook"]),
                         ("https://www.facebook.com/chezlea", "https://www.instagram.com/chez.lea/", "https://www.facebook.com/profile.php?id=100012345678"))
        self.assertEqual({h for h, _ in VUES}, {"renvoi.example.be"})

    def test_site_d_un_autre(self):
        autre = "<body>" + "<p>Assurances et placements financiers pour les particuliers.</p>" * 20 + '<a href="mailto:x@banque-zz.be">x</a>'
        PAGES[("banque-zz.be", "/")] = autre
        r = self.lire("http://banque-zz.be/")
        self.assertEqual((r["statut_site"], r["emails"], r["reservation"]), (solutions.FOREIGN, "", ""))
        PAGES[("banque-zz.be", "/")] = autre + "Tél. 081/00.00.00"
        self.assertEqual(self.lire("http://banque-zz.be/")["emails"], "x@banque-zz.be")
        PAGES[("annuaire-zz.be", "/be/namur/restaurants/chez-lea")] = LONG + "contact@annuaire-zz.be"
        self.assertEqual(self.lire("http://annuaire-zz.be/be/namur/restaurants/chez-lea")["emails"], "")

    def test_erreurs(self):
        PAGES[("a.example.be", "/")] = LONG
        PAGES[("b.example.be", "/")] = lambda s: s.repondre("non", 403)
        PAGES[("c.example.be", "/")] = '<meta http-equiv="refresh" content="0; url=/vrai">'
        PAGES[("c.example.be", "/vrai")] = LONG
        PAGES[("d.example.be", "/")] = renvoi("http://d.example.be/")
        PAGES[("e.example.be", "/")] = lambda s: s.repondre("%PDF", 200, Content_Type="application/pdf")
        lignes = self.lire("http://a.example.be/ancienne-page", "http://b.example.be/", "http://c.example.be/", "http://d.example.be/", "http://e.example.be/",
                           "http://mort.example.be/", "http://[::1", "http://a.example.be/ancienne-page/")
        self.assertEqual([l["statut_site"] for l in lignes], [solutions.ACTIVE, solutions.BLOCKED, solutions.ACTIVE, solutions.BLOCKED, solutions.BLOCKED,
                                                              solutions.DOWN, "", solutions.ACTIVE])
        self.assertEqual({l["reservation"] for l in lignes if l["statut_site"] != solutions.ACTIVE}, {""})
        self.assertEqual({l["statut_site"] for l in self.lire(*(f"http://mort{i}.example.be/" for i in range(6)))}, {""})  # notre connexion, pas eux
        with mock.patch.object(sites, "_accueil", side_effect=RuntimeError):
            self.assertEqual(self.lire("http://a.example.be/")["statut_site"], "")

    def test_page_piegee(self):
        """Trop gros une fois décompressé, trop lent, ou fait de milliers de balises ouvertes."""
        PAGES[("gros.example.be", "/")] = lambda s: s.repondre(gzip.compress(b"a" * 30_000_000), Content_Encoding="gzip")
        self.assertEqual(len(sites._telecharger("http://gros.example.be/").html), sites.TAILLE)
        def goutte(s):
            s.send_response(200)
            s.end_headers()
            try:
                for _ in range(100):
                    s.wfile.write(b"a")
                    s.wfile.flush()
                    time.sleep(0.1)
            except OSError:
                pass
        PAGES[("lent.example.be", "/")] = goutte
        debut = time.monotonic()
        with mock.patch.object(sites, "DELAI", 0.3):
            self.assertEqual(sites._telecharger("http://lent.example.be/").html, "")
        for motif in ("<!--", "<script>", "<a ", "<style "):
            code = sites._assainir(motif * 30_000)
            solutions.find_solutions(code, "http://a.be"), solutions.visible_text(code), sites._emails(code, "a.be"), sites._reseaux(code, ["abcd"])
        self.assertLess(time.monotonic() - debut, 6)

    def test_emails(self):
        cf = "".join(f"{b ^ 0x2a:02x}" for b in b"\x00" + "resa@lea-zz.be".encode())
        page = f"""agence@web-zz.com <img src="logo@2x.png"> exemple@lea-zz.be votre.email@domaine.com abc123@o12.ingest.sentry.io no-reply@lea-zz.be
          <a href="mailto:Lea%40gmail.com?subject=x">écrire</a> <a data-cfemail="{cf}">[email protected]</a> &#105;nfo&#64;lea-zz.be  jobs [at] lea-zz [point] be
          <script>var a="dev@biblio-zz.js"; b="auteur@biblio-zz.com"</script>"""
        self.assertEqual(sites._emails(page, "www.lea-zz.be"), ["resa@lea-zz.be", "info@lea-zz.be", "jobs@lea-zz.be", "lea@gmail.com", "agence@web-zz.com"])
        self.assertEqual(sites._emails("brasseriefrançois@lea-zz.be été-x@lea-zz.be contact@apd-gba.be", "lea-zz.be"), [])
        for bonne in ("monique@lea-zz.be", "mail@lea-zz.be", "john@lea-zz.be", "uwe@lea-zz.be"):
            self.assertEqual(sites._emails(bonne, "lea-zz.be"), [bonne])

    def test_reseaux(self):
        for lien, attendu in {
            "//facebook.com/chezlea": "https://www.facebook.com/chezlea", "https://www.facebook.com/profile.php?id=100012345": "https://www.facebook.com/profile.php?id=100012345",
            "https://www.facebook.com/p/": None, "https://fr-fr.facebook.com/p/Chez-Lea-100064123456/": "https://www.facebook.com/p/Chez-Lea-100064123456",
            "https://www.facebook.com/chezlea/posts/123": None, "https://www.facebook.com/sharer.php?u=x": None, "https://developers.facebook.com/docs": None,
            "https://www.instagram.com/p/Cabc/": None, "https://www.instagram.com/chez.lea/?hl=fr": "https://www.instagram.com/chez.lea/", "https://instagram.com/wix": None,
            "https://be.linkedin.com/company/chez-lea/about": "https://www.linkedin.com/company/chez-lea", "https://www.linkedin.com/shareArticle?url=x": None,
            "https://www.tiktok.com/@chezlea/video/1": None, "https://www.tiktok.com/@chezlea": "https://www.tiktok.com/@chezlea",
            "https://www.youtube.com/watch?v=abc": None, "https://www.youtube.com/@chezlea": "https://www.youtube.com/@chezlea",
            "https://twitter.com/intent/tweet": None, "https://twitter.com/chezlea": "https://x.com/chezlea", "https://netflix.com/chezlea": None}.items():
            self.assertEqual((sites._reseau(lien) or (None, None))[1], attendu, lien)
        page = '<a href="https://facebook.com/agence-web">.</a>' * 3 + '<a href="https://facebook.com/lea.namur">.</a>'
        self.assertEqual(sites._reseaux(page, ["leanamur"]), {"facebook": "https://www.facebook.com/lea.namur"})
        self.assertEqual(list(sites._reseaux(page, ["leanamur"])), [r for r in sites.RESEAUX if r == "facebook"])


class Securite(unittest.TestCase):
    def test_adresses_ip(self):
        for ip in ("127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "255.255.255.255", "240.0.0.1",
                   "::1", "::", "fe80::1%eth0", "fc00::1", "fd00:ec2::254", "ff02::1", "::ffff:127.0.0.1", "::ffff:8.8.8.8", "64:ff9b::7f00:1", "64:ff9b::808:808",
                   "2002:7f00:1::", "2001:0:7f00:1::", "::127.0.0.1", "2001:db8::1"):
            self.assertFalse(sites._publique(ip), ip)
        for ip in ("8.8.8.8", "2a00:1450:4007::1"):
            self.assertTrue(sites._publique(ip), ip)

    def test_adresses_refusees(self):
        for a in ("file:///etc/passwd", "ftp://a.be/", "http://a.be:8080/", "http://a.be:22/", "javascript:alert(1)", "http://", "gopher://a.be"):
            with self.assertRaises(sites._Echec):
                sites._controler(a)
        self.assertEqual(sites._controler("http://moi:secret@a.be/x#y").geturl(), "http://a.be/x")
        self.assertNotIn("\n", sites._controler("http://a.be/x\r\nHost: b").geturl())

    def test_connexion_a_l_ip_verifiee(self):
        """Une seule résolution, et la connexion part vers cette IP ; un nom qui mène chez soi n'est jamais ouvert."""
        appels = []
        def resoudre(ips):
            return lambda *a, **k: (appels.append("dns"), [(2, 1, 6, "", (ip, 80)) for ip in ips])[1]
        def ouvrir(cible, delai):
            appels.append(cible)
            raise OSError
        for ips, attendu in ((["127.0.0.1"], ["dns"]), (["169.254.169.254", "8.8.8.8"], ["dns", ("8.8.8.8", 80)])):
            del appels[:]
            with mock.patch("socket.getaddrinfo", resoudre(ips)), mock.patch("socket.create_connection", ouvrir), self.assertRaises(sites._Echec):
                sites._connecter("piege.be", 80, time.monotonic() + 5)
            self.assertEqual(appels, attendu)

    def test_redirection_controlee(self):
        """Un site public qui redirige vers l'ordinateur ou un port interdit : jamais suivi."""
        demandes = []
        def connecter(hote, port, fin):
            demandes.append(hote)
            if hote != "public.be":
                raise sites._Echec
            return socket.create_connection(("127.0.0.1", PORT), 2)
        with mock.patch.object(sites, "_connecter", connecter):
            for vers in ("http://public.be:8080/x", "file:///c:/windows/win.ini"):
                PAGES[("public.be", "/")] = renvoi(vers)
                del demandes[:]
                self.assertEqual(sites._telecharger("http://public.be/").html, "")
                self.assertEqual(demandes, ["public.be"])


# ── Les listes ────────────────────────────────────────────────────────────────
class Listes(unittest.TestCase):
    def test_aller_retour(self):
        valeurs = ["=1+1", "+32 81 22 11 23", "+3281221123", "-5", "@x", "\t=1", "'=x", "'t Pakhuis", "a;b", 'dit "oui"', "deux\n\nlignes", " =1", "é€", ""]
        with tempfile.TemporaryDirectory() as d:
            chemin = os.path.join(d, "l.csv")
            listes.ecrire(chemin, [{"nom": v, "autre": 3} for v in valeurs], ["nom", "autre", "absente"])
            with open(chemin, encoding="utf-8-sig") as f:
                brut = f.read()
            self.assertEqual([l["nom"] for l in listes.charger(chemin)], valeurs)
            self.assertEqual(listes.charger(chemin)[0], {"nom": "=1+1", "autre": "3", "absente": ""})
            self.assertNotRegex(brut, r'(?m)^"?\s*[=@\-]')
            self.assertIn("\n+32 81 22 11 23;", brut)
            self.assertIn("\n'+3281221123;", brut)
            for octets in ("nom,ville\nLéa,Liège\n".encode(), "nom;ville\r\nLéa;Liège\r\n".encode("cp1252"), "\ufeffnom;ville\nLéa;Liège\n".encode()):
                with open(chemin, "wb") as f:
                    f.write(octets)
                self.assertEqual(listes.charger(chemin), [{"nom": "Léa", "ville": "Liège"}])
            with self.assertRaises(ValueError) as c:
                listes.charger(os.path.join(d, "absent.csv"))
            self.assertIn("absent.csv", str(c.exception))

    def test_montrer(self):
        self.assertEqual(listes.montrer("a\x1b[31mb\u202e\n c\x00\u200b", 20), "a [31mb c")
        self.assertEqual(listes.montrer("abcdef", 4), "abc…")
        self.assertEqual(listes.montrer(None, 4), "")


if __name__ == "__main__":
    unittest.main()
