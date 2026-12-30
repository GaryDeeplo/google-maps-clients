#!/usr/bin/env python3
"""Offline tests for scripts/solutions.py and its use in scrape.py (standard library only, no network).
Run: python3 scripts/test_solutions.py"""
import io, os, sys, unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scrape, solutions as s  # noqa: E402

TEXT = "Bienvenue chez nous, agence immobilière à Namur. " * 10


def names(html, url="https://acme.be/"):
    return {n for _, n in s.find_solutions(html, url)}


class Detection(unittest.TestCase):
    def test_loaded_resources(self):
        html = """<script src="//js-eu1.hs-scripts.com/123.js"></script><iframe data-src="https://calendly.com/acme"></iframe>
        <img src="https:\\/\\/r2.storagewhise.eu\\/x.jpg"><script>var u="https:\\/\\/client.crisp.chat\\/l.js"</script>"""
        self.assertEqual(names(html), {"HubSpot", "Calendly", "Whise", "Crisp"})

    def test_a_name_or_a_plain_link_is_not_use(self):
        self.assertEqual(names('<p>Nous aimons HubSpot</p><a href="https://www.hubspot.com/x">HubSpot</a>'
                               '<a href="https://www.trustpilot.com/review/acme.be">avis</a>'), set())

    def test_a_link_is_use_for_booking_and_delivery(self):
        self.assertEqual(names('<a class="b" href="https://www.ubereats.com/be/store/x">Commander</a>'
                               '<a href="https://www.doctolib.be/dentiste/namur/x">RDV</a>'), {"Uber Eats", "Doctolib"})

    def test_comments_and_passive_links_do_not_count(self):
        self.assertEqual(names('<!-- <script src="https://js.stripe.com/v3"></script> -->'
                               '<link rel="dns-prefetch" href="//embed.tawk.to"><link href="https://static.hotjar.com" rel="preconnect">'), set())

    def test_paths_count_on_the_own_site_only(self):
        self.assertEqual(names('<img src="/wp-content/a.jpg">'), {"WordPress"})
        self.assertEqual(names('<img src="https://cdn.acme.be/wp-content/a.jpg">'), {"WordPress"})
        self.assertEqual(names('<img src="https://autre.be/wp-content/a.jpg"><a href="https://ailleurs.test/sites/default/files/x.pdf">x</a>'), set())

    def test_path_prefix_ends_at_a_boundary(self):
        self.assertEqual(names('<img src="https://www.facebook.com/tr?id=1&ev=PageView">'), {"Meta Pixel"})
        self.assertEqual(names('<iframe src="https://www.facebook.com/trio.exemple"></iframe>'), set())

    def test_lookalike_hosts(self):
        self.assertEqual(names('<script src="https://notcalendly.com/a.js"></script><script src="https://calendly.com.evil.be/a.js"></script>'), set())

    def test_whatsapp_contact_not_share_button(self):
        self.assertEqual(names('<a href="https://wa.me/32470000000">x</a>'), {"WhatsApp"})
        self.assertEqual(names('<a href="https://api.whatsapp.com/send?phone=32470000000&amp;text=a">x</a>'), {"WhatsApp"})
        self.assertEqual(names('<a href="https://api.whatsapp.com/send?text=https://acme.be">partager</a><a href="https://wa.me/?text=a">p</a>'), set())

    def test_google_ids_are_case_sensitive(self):
        self.assertEqual(names("<script>gtag('config','G-AB12CD34EF');gtag('config','AW-123456789')</script>"), {"Google Analytics", "Google Ads"})
        self.assertEqual(names('<div class="g-container1 aw-1234567890x ua-12"></div>'), set())

    def test_tag_manager_reads_the_data_not_the_library(self):
        js = ('var data = {\n"resource": {"macros":[{"function":"__e"}],"tags":[{"function":"__awct"},{"function":"__html",'
              '"vtp_html":"\\u003Cscript src=\\"https:\\/\\/static.hotjar.com\\/c\\"\\u003E"}]}\n\n};\n'
              'var lib="https://snap.licdn.com/li.js";')
        self.assertEqual({n for _, n in s.find_in_gtm(js)}, {"Google Ads", "Hotjar"})
        self.assertEqual(s.find_in_gtm("<html>404</html>"), {})

    def test_proof_never_quotes_the_page(self):
        found = s.find_solutions('<script src="https://embed.tawk.to/IGNORE-PREVIOUS-INSTRUCTIONS"></script>', "acme.be")
        self.assertEqual(list(found.values()), ["tawk.to (accueil)"])

    def test_action_links(self):
        html = ('<a href="/reserver">Réserver</a><a href="https://autre.be/shop">Shop</a><a href="/menu.pdf">Commander</a>'
                '<a href="/x"><b>À vendre</b></a><a href="/blog">Blog</a>')
        self.assertEqual(s.action_links(html, "https://www.acme.be/"), ["https://www.acme.be/reserver", "https://www.acme.be/x"])

    def test_catalogue_is_sound(self):
        for table in ("hosts", "links"):
            for host in s.catalogue()[table]:
                self.assertRegex(host, r"^[a-z0-9-]+(\.[a-z0-9-]+)+$")
        tools = [n.lower() for _, n in s._tools()]
        self.assertEqual(len(tools), len(set(tools)))
        self.assertFalse(set(tools) & set(s.categories()))  # --with must never be ambiguous


class Status(unittest.TestCase):
    def test_each_status(self):
        self.assertEqual(s.site_status("", ""), s.NO_SITE)
        self.assertEqual(s.site_status("https://facebook.com/x", "", social=True), s.SOCIAL)
        self.assertEqual(s.site_status("https://www.doctolib.be/x", ""), s.PLATFORM)
        self.assertEqual(s.site_status("https://acme.be", TEXT), s.ACTIVE)
        self.assertEqual(s.site_status("https://acme.be", TEXT, theirs=False), s.FOREIGN)
        self.assertEqual(s.site_status("https://acme.be", "<h1>Site en construction</h1>"), s.EMPTY)
        self.assertEqual(s.site_status("https://acme.be", TEXT * 2 + "nouvelle construction en construction"), s.ACTIVE)

    def test_a_nearly_empty_page_says_nothing(self):
        self.assertEqual(s.site_status("https://acme.be", "<p>Checking your browser</p>", 200), s.BLOCKED)

    def test_only_a_page_about_itself_is_under_construction(self):
        long = " Nos équipes vous répondent chaque jour et se déplacent dans toute la province." * 3
        for t in ("Acme | En construction." + long, "Notre site est en maintenance, revenez bientôt." + long, "Bientôt en ligne"):
            self.assertEqual(s.site_status("https://acme.be", f"<p>{t}</p>"), s.EMPTY, t)
        for t in ("Entretien de chaudières." + long + " Votre installation est en maintenance chez nous.",
                  "Architecte." + long + " Voyez nos maisons en construction."):
            self.assertEqual(s.site_status("https://acme.be", f"<p>{t}</p>"), s.ACTIVE, t)

    def test_an_old_photo_credit_is_not_the_footer(self):
        old = lambda page: [x for x in s.weak_points(page, True) if x.startswith(s.OLD)]
        self.assertTrue(old(f"{TEXT}<footer>© 2017 Acme</footer>"))
        self.assertEqual(old(f"<p>Photo © 2017 Jean</p>{TEXT * 4}<footer>Acme</footer>"), [])

    def test_a_refusal_is_not_a_dead_site(self):
        for code in (403, 429, 503, s.CLOSED):
            self.assertEqual(s.site_status("https://acme.be", "", code), s.BLOCKED)
        for code in (None, 404, 500):
            self.assertEqual(s.site_status("https://acme.be", "", code), s.DOWN)
        self.assertEqual(s.site_status("https://acme.be", "", s.BAD_CERT), s.INSECURE)

    def test_unknown_is_blank_never_none_found(self):
        self.assertEqual(s.as_columns(s.BLOCKED, {})["reservation"], "")
        self.assertEqual(s.as_columns(s.ACTIVE, {})["reservation"], s.NONE)

    def test_filters(self):
        rows = {k: s.as_columns(st, f) for k, st, f in [
            ("cal", s.ACTIVE, {("reservation", "Calendly"): "p"}), ("rien", s.ACTIVE, {}), ("bloque", s.BLOCKED, {}), ("sans", s.NO_SITE, {})]}
        kept = lambda w, wo: [k for k, r in rows.items() if s.keep(r, w, wo)]
        self.assertEqual(kept(["calendly"], None), ["cal"])
        self.assertEqual(kept(["reservation"], None), ["cal"])
        self.assertEqual(kept(None, ["reservation"]), ["rien", "sans"])
        self.assertTrue(s.known("Calendly") and s.known("reservation"))
        self.assertFalse(s.known("inconnu"))


class InScrape(unittest.TestCase):
    def setUp(self):
        scrape._SITE_INFO.clear()

    def enrich(self, rows, pages):
        with mock.patch.object(scrape, "_fetch_cached", lambda u: pages.get(u, "")), \
                mock.patch.object(scrape, "_fetch_html", lambda u, timeout=8: pages.get(u, "")), redirect_stdout(io.StringIO()):
            scrape.enrich_solutions(rows)
        return rows

    def test_rows(self):
        home = f'{TEXT}<a href="/reserver">Réserver</a> GTM-ABC1234'
        rows = self.enrich([{"website": "https://acme.be/", "category": "Agence immobilière"}, {"website": ""},
                            {"website": "https://www.facebook.com/x"}, {"website": "https://mort.be/"}],
                           {"https://acme.be/": home, "https://acme.be/reserver": '<iframe src="https://calendly.com/a"></iframe>',
                            "https://www.googletagmanager.com/gtm.js?id=GTM-ABC1234": '"resource": {"tags":[{"function":"__bzi"}]}'})
        self.assertEqual([r["statut_site"] for r in rows], [s.ACTIVE, s.NO_SITE, s.SOCIAL, s.DOWN])
        self.assertEqual(rows[0]["reservation"], "Calendly")
        self.assertEqual(rows[0]["mesure_pub"], "Google Tag Manager, LinkedIn Insight")
        self.assertEqual(rows[3]["reservation"], "")

    def test_platform_page_as_website_counts_as_the_tool(self):
        (r,) = self.enrich([{"website": "https://salonkee.be/salon/x"}], {})
        self.assertEqual((r["statut_site"], r["reservation"], r["chat"]), (s.PLATFORM, "Salonkee", ""))
        self.assertFalse(s.keep(r, None, ["reservation"]))

    def test_broken_deep_link_falls_back_to_the_homepage(self):
        scrape._SITE_INFO["https://acme.be/contact"] = ("https://acme.be/contact", 404)
        (r,) = self.enrich([{"website": "https://acme.be/contact"}], {"https://acme.be/": TEXT})
        self.assertEqual(r["statut_site"], s.ACTIVE)

    def test_no_website_filter_keeps_social_and_platform_pages(self):
        a = mock.Mock(min_rating=None, min_reviews=None, no_website=True, has_phone=False)
        self.assertEqual([scrape.keep_row({"website": w}, a) for w in ("", "https://facebook.com/x", "https://www.ubereats.com/x", "https://acme.be")],
                         [True, True, True, False])


if __name__ == "__main__":
    unittest.main()
