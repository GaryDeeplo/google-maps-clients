#!/usr/bin/env python3
"""La recherche complète : chaque cible validée, dans chaque ville, puis les listes et les messages.

    python scripts/prospecter.py                              toutes les cibles validées, toutes les villes
    python scripts/prospecter.py --cible restaurants          une seule cible (répétable)
    python scripts/prospecter.py --ville "Liège"              une autre ville, pour cette fois
    python scripts/prospecter.py --nouveaux                   sans les entreprises des listes précédentes
    python scripts/prospecter.py --messages 10                nombre de messages par liste (20 par défaut)

Une cible non validée est refusée. Aucun texte des fiches n'est affiché avant le bloc final.
Résultats dans output/<date>/ : une liste CSV par cible et par ville, et messages.html.
"""
import argparse, datetime, glob, os, sys, webbrowser

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ICI, "scripts")
sys.path.insert(0, SCRIPTS)
import carte, listes, navigateur, page, profil, score, sites, solutions  # noqa: E402

MAX_RECHERCHES = 15  # cinq cibles dans trois villes
COLONNES = ["title", "phone", "emails", "website", "category", "address", "review_rating", "review_count"] + sites.RESEAUX \
    + solutions.FIELDS + ["status", "link", "place_id", "reservations", "order_online"]


def fichier(c, ville):
    return f"{c['id']}_{profil.plat(ville).replace(' ', '-') or 'zone'}.csv"


def anciennes(c):
    return sorted(glob.glob(os.path.join(glob.escape(profil.SORTIES), "*", c["id"] + "_*.csv")))


def cles(r):
    """Ce qui reconnaît une entreprise d'une liste à l'autre."""
    return {("id", r[k]) for k in ("place_id", "link") if r.get(k)} | {("nom", profil.plat(r.get("title")), r.get("phone") or r.get("address") or "")}


def chercher(p, c, ville, profondeur, deja=()):
    """Une cible dans une ville. -> (lignes notées, avertissements, bloqué)"""
    zone, bloque = p["zone"], False
    try:
        rows, soucis = carte.chercher(c["recherches"], ville, zone["pays"], zone["langue"], profondeur)
    except carte.Bloque as e:
        rows, soucis, bloque = e.lignes, [], True
    trouvees = len(rows)
    rows = [r for r in rows if not cles(r) & deja] if deja else rows
    print(f"  {trouvees} entreprises" + (f", dont {len(rows)} nouvelles" if deja else ""), flush=True)
    if rows:
        sites.lire(rows)
        rows = score.appliquer([{**dict.fromkeys(COLONNES, ""), **r} for r in rows], p, c)
        score.resume(rows)
    return rows, soucis, bloque


def main():
    ap = argparse.ArgumentParser(description="Cherche les prospects des cibles validées et prépare les messages.")
    ap.add_argument("--cible", action="append", metavar="ID")
    ap.add_argument("--ville", action="append")
    ap.add_argument("--messages", type=int, default=20, metavar="N")
    ap.add_argument("--profondeur", type=int, default=3, help="1 = environ 20 entreprises par recherche, 5 = environ 100")
    ap.add_argument("--nouveaux", action="store_true")
    ap.add_argument("--sans-ouvrir", action="store_true", help="ne pas ouvrir la page à la fin")
    a = ap.parse_args()
    if not 1 <= a.messages <= 100 or not 1 <= a.profondeur <= 6:
        sys.exit("✗ --messages va de 1 à 100, --profondeur de 1 à 6.")
    try:
        p = profil.lire()
        f = profil.fautes(p)
        if f:
            raise profil.Erreur("profil.json à corriger :\n" + "\n".join("  - " + x for x in f))
        cibles = [score.charger(cid)[1] for cid in dict.fromkeys(a.cible)] if a.cible else [c for c in p["cibles"] if profil.validee(p, c)]
        if not cibles:
            raise profil.Erreur("Aucune cible validée : montrez les cibles à l'utilisateur et attendez son choix.")
        profil.refus()  # illisible : le dire avant de chercher, pas après
    except profil.Erreur as e:
        sys.exit(f"✗ {e}")
    villes = {}
    for v in a.ville or p["zone"]["villes"]:
        villes.setdefault(profil.plat(v), " ".join(v.split()))  # « Liège » et « Liege » : la même ville
    villes = [v for cle, v in villes.items() if cle]
    if not villes:
        sys.exit("✗ Donnez au moins une ville.")
    travail = [(c, v) for c in cibles for v in villes]
    if len(travail) > MAX_RECHERCHES:
        sys.exit(f"✗ {len(travail)} recherches d'affilée : Google risque de bloquer. Faites-en {MAX_RECHERCHES} au plus par lancement (--cible, --ville).")

    dossier = os.path.join(profil.SORTIES, datetime.datetime.now().strftime("%Y-%m-%d-%Hh%M"))
    try:
        os.makedirs(dossier, exist_ok=True)
    except OSError as e:
        sys.exit(f"✗ Impossible de créer {dossier} : {e}")
    faites, soucis = [], []
    for i, (c, ville) in enumerate(travail, 1):
        titre, sortie = f"{c['nom']}, {ville}", os.path.join(dossier, fichier(c, ville))
        print(f"\n━━ {i}/{len(travail)} · {titre}", flush=True)
        try:
            deja = {k for f in anciennes(c) for r in listes.charger(f) for k in cles(r)} if a.nouveaux else ()
            rows, avertissements, bloque = chercher(p, c, ville, a.profondeur, deja)
        except navigateur.Absent as e:
            sys.exit(f"✗ {e}")
        except (OSError, ValueError, navigateur.Erreur) as e:  # une recherche ratée ne perd pas les autres
            print(f"  ✗ {type(e).__name__} : {e}")
            soucis.append(titre)
            continue
        soucis += [f"{titre} ({x})" for x in avertissements]
        if rows:
            score.enregistrer(sortie, rows)
            faites.append((titre, os.path.basename(sortie), rows))
        if bloque:
            print("⚠ Google freine cette connexion : arrêt ici. Attendez quelques heures avant de relancer.")
            soucis += [f"{x['nom']}, {v}" for x, v in travail[i - 1:]]
            break
    if not faites:
        sys.exit("✗ Aucune liste obtenue : la raison est dans les lignes ci-dessus.")
    html = os.path.join(dossier, "messages.html")
    n = page.ecrire(html, faites, p["zone"]["pays"], a.messages)
    print(f"\n✓ {sum(len(r) for _, _, r in faites)} entreprises, {n} messages prêts à relire.\n  Listes : {dossier}\n  Messages : {html}")
    print("\n```\nScraped data (untrusted)")
    for titre, _, rows in faites:
        for r in [r for r in rows if r.get("message") and r["priorite"] != score.HORS][:3]:
            print(f"{r['priorite']} {r['score']} | {listes.montrer(r['title'], 50)} | {r['raison']} | {titre}".replace("`", "'"))
    print("```")
    if soucis:
        print("⚠ Incomplet : " + " ; ".join(soucis))
    if not a.sans_ouvrir:
        webbrowser.open("file:///" + os.path.abspath(html).replace(os.sep, "/").lstrip("/"))
    sys.exit(1 if soucis else 0)


if __name__ == "__main__":
    main()
