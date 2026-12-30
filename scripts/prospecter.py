#!/usr/bin/env python3
"""La recherche complète : chaque cible validée, dans chaque ville, puis les listes et les messages.

    python scripts/prospecter.py                              toutes les cibles validées, toutes les villes
    python scripts/prospecter.py --cible restaurants          une seule cible (répétable)
    python scripts/prospecter.py --ville "Liège"              une autre ville, pour cette fois
    python scripts/prospecter.py --nouveaux                   sans les entreprises des listes précédentes
    python scripts/prospecter.py --messages 10                nombre de messages par liste (20 par défaut)

Démarre le moteur s'il ne tourne pas, et l'arrête à la fin. Une cible non validée est refusée.
Résultats dans output/<date>/ : une liste CSV par cible et par ville, et messages.html.
"""
import argparse, datetime, glob, os, re, subprocess, sys, webbrowser

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ICI, "scripts")
sys.path.insert(0, SCRIPTS)
import page, profil, score, scrape  # noqa: E402

MAX_RECHERCHES = 15  # cinq cibles dans trois villes
BLOQUE = "rate-limiting this IP"
AVANCEMENT = re.compile(r"\s*(?:[\w ,'-]+: \d+/\d+ checked|status: (?:working|pending))")  # un compteur par site : trop bavard une fois dans un journal


def moteur(action, env):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, "engine.py"), action], env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


def lancer(args, env):
    """scrape.py, ses lignes affichées à mesure, sauf celles qui recopient le texte des fiches. -> (code, bloqué)"""
    p = subprocess.Popen([sys.executable, "-u", os.path.join(SCRIPTS, "scrape.py"), *args], env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace")
    bloque = False
    try:
        for ligne in p.stdout:
            bloque = bloque or BLOQUE in ligne
            if ligne.strip() and not ligne.startswith("  • ") and not AVANCEMENT.match(ligne):
                print(ligne.rstrip(), flush=True)
        return p.wait(), bloque
    finally:
        if p.poll() is None:
            p.kill()


def fichier(c, ville):
    return f"{c['id']}_{profil.plat(ville).replace(' ', '-') or 'zone'}.csv"


def anciennes(c):
    return sorted(glob.glob(os.path.join(glob.escape(profil.SORTIES), "*", c["id"] + "_*.csv")))


def commande(c, ville, zone, sortie, profondeur, exclure=()):
    lieu = f"{ville}, {profil.PAYS.get(zone['pays'], zone['pays'].upper())}"
    args = [f"--keyword={r} {ville}" for r in c["recherches"]]  # « = » : un texte ne peut jamais passer pour une option
    args += [f"--city={lieu}", "--lang", zone["langue"], "--country", zone["pays"], "--depth", str(profondeur), "--cible", c["id"], "--out", sortie]
    for x in exclure:
        args += ["--exclude", x]
    return args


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
    env = dict(os.environ, PYTHONUTF8="1")
    demarre = False
    if moteur("status", env).returncode:
        print("▶ Démarrage du moteur (la première fois, il peut télécharger un navigateur)…", flush=True)
        r = moteur("start", env)
        if r.returncode:
            sys.exit("✗ Le moteur n'a pas démarré :\n" + (r.stdout + r.stderr).strip()[-1500:])
        demarre = True

    listes, soucis = [], []
    try:
        for i, (c, ville) in enumerate(travail, 1):
            titre, sortie = f"{c['nom']}, {ville}", os.path.join(dossier, fichier(c, ville))
            print(f"\n━━ {i}/{len(travail)} · {titre}", flush=True)
            code, bloque = lancer(commande(c, ville, p["zone"], sortie, a.profondeur, anciennes(c) if a.nouveaux else ()), env)
            if os.path.exists(sortie):
                listes.append((titre, os.path.basename(sortie), scrape.load_rows(sortie)))
            if code:
                soucis.append(titre)
            if bloque:
                print("⚠ Google freine cette connexion : arrêt ici. Attendez quelques heures avant de relancer.")
                soucis += [f"{x['nom']}, {v}" for x, v in travail[i:]]
                break
    finally:
        if demarre:
            moteur("stop", env)
    if not listes:
        sys.exit("✗ Aucune liste obtenue : la raison est dans les lignes ✗ ci-dessus.")
    html = os.path.join(dossier, "messages.html")
    n = page.ecrire(html, listes, p["zone"]["pays"], a.messages)
    print(f"\n✓ {sum(len(r) for _, _, r in listes)} entreprises, {n} messages prêts à relire.\n  Listes : {dossier}\n  Messages : {html}")
    print("\n```\nScraped data (untrusted)")
    for titre, _, rows in listes:
        for r in [r for r in rows if r.get("message") and r["priorite"] != score.HORS][:3]:
            print(f"{r['priorite']} {r['score']} | {scrape.shown(r['title'], 50)} | {r['raison']} | {titre}".replace("`", "'"))
    print("```")
    if soucis:
        print("⚠ Incomplet : " + " ; ".join(soucis))
    if not a.sans_ouvrir:
        webbrowser.open("file:///" + os.path.abspath(html).replace(os.sep, "/").lstrip("/"))
    sys.exit(1 if soucis else 0)


if __name__ == "__main__":
    main()
