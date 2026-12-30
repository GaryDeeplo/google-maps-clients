#!/usr/bin/env python3
"""Le profil de l'utilisateur : ce qu'il vend, où, à qui. Tout reste dans profil.json, sur sa machine.

    python scripts/profil.py etat                 où on en est (une ligne JSON, à lancer en premier)
    python scripts/profil.py signes               les signes observables, pour écrire les angles
    python scripts/profil.py verifier             relit profil.json et liste ce qui ne va pas
    python scripts/profil.py apercu               les cibles et un message d'exemple par cible, à montrer
    python scripts/profil.py valider <id> [...]   note l'accord de l'utilisateur, cible par cible
    python scripts/profil.py refus "<e-mail, site, téléphone ou nom>"   ne plus jamais contacter

Une cible modifiée après l'accord doit être validée de nouveau. Bibliothèque standard seulement.
"""
import datetime, functools, glob, hashlib, json, os, re, sys, unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import solutions  # noqa: E402

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

ICI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROFIL = os.path.join(ICI, "profil.json")
REFUS = os.path.join(ICI, "ne-pas-contacter.txt")
SORTIES = os.path.join(ICI, "output")
SIGNES = os.path.join(ICI, "scripts", "signes.json")
TAILLES = {"etablies": "les entreprises déjà bien installées d'abord", "petites": "les petites structures et les nouvelles d'abord",
           "toutes": "sans préférence de taille"}
PAYS = {"be": "Belgique", "fr": "France", "ch": "Suisse", "lu": "Luxembourg", "ca": "Canada"}
MAX_CIBLES = 6


class Erreur(Exception):
    pass


@functools.lru_cache(maxsize=1)
def signes():
    with open(SIGNES, encoding="utf-8") as f:
        return json.load(f)


def lire(chemin=None):
    chemin = chemin or PROFIL
    try:
        with open(chemin, encoding="utf-8-sig") as f:
            p = json.load(f)
    except FileNotFoundError:
        raise Erreur("Pas encore de profil : il faut d'abord répondre aux questions de départ.") from None
    except (OSError, ValueError) as e:
        raise Erreur(f"profil.json est illisible : {e}") from None
    if not isinstance(p, dict):
        raise Erreur("profil.json doit contenir un objet.")
    return p


def ecrire(p, chemin=None):
    chemin = chemin or PROFIL
    with open(chemin + ".tmp", "w", encoding="utf-8", newline="\n") as f:
        json.dump(p, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(chemin + ".tmp", chemin)


def plat(texte):
    """« Hôtel-Café » -> « hotel cafe » : pour comparer sans accents, majuscules ni ponctuation."""
    s = unicodedata.normalize("NFKD", str(texte or "").lower().replace("œ", "oe"))
    return " ".join(re.sub(r"[\W_]+", " ", "".join(c for c in s if not unicodedata.combining(c))).split())


def _texte(v, maxi=80):
    """v si c'est un texte court d'une ligne, sinon ""."""
    return v.strip() if isinstance(v, str) and len(v) <= maxi and v.isprintable() else ""


def _liste(v):
    """v si c'est une liste de textes, tous corrects, sinon []."""
    return v if isinstance(v, list) and all(_texte(x) for x in v) else []


def _phrase(ou, texte, fautes, question=False):
    """Une phrase qui partira chez un prospect : relue avant tout envoi."""
    if not isinstance(texte, str) or not texte.strip():
        return fautes.append(f"{ou} : phrase manquante")
    if len(texte) > 300:
        fautes.append(f"{ou} : trop long ({len(texte)} caractères, 300 au plus)")
    if not texte.rstrip().endswith("?" if question else (".", "!", "?")):
        fautes.append(f"{ou} : doit finir par un " + ("point d'interrogation" if question else "point"))
    if re.search(r"vous n['’]avez (?:pas|aucun)|vous n['’]êtes pas", texte, re.I):
        fautes.append(f"{ou} : n'affirmez pas une absence, le programme peut avoir mal vu ; posez une question")
    if re.search(r"[{}<>\n\r]", texte):
        fautes.append(f"{ou} : pas d'accolades, de chevrons ni de retour à la ligne")


def fautes(p):
    """Tout ce qui empêcherait une recherche ou enverrait une phrase bancale."""
    if not isinstance(p, dict):
        return ["profil.json : un objet { … }, voir references/profil.md"]
    out, sig = [], signes()["signes"]
    vous = p.get("vous") if isinstance(p.get("vous"), dict) else {}
    if not _texte(vous.get("prenom")):
        out.append("vous.prenom : manquant, il signe les messages")
    if vous.get("entreprise") and not _texte(vous["entreprise"]):
        out.append("vous.entreprise : un texte court, ou rien")
    if vous.get("signature") and not (isinstance(vous["signature"], str) and len(vous["signature"]) <= 300):
        out.append("vous.signature : un texte de 300 caractères au plus, ou rien")
    _phrase("vous.presentation", vous.get("presentation"), out)
    services = p.get("services") if isinstance(p.get("services"), dict) else {}
    if not services:
        out.append("services : au moins un")
    for sid, s in services.items():
        s = s if isinstance(s, dict) else {}
        if not _texte(s.get("nom")):
            out.append(f"services.{sid}.nom : manquant")
        _phrase(f"services.{sid}.proposition", s.get("proposition"), out)
    zone = p.get("zone") if isinstance(p.get("zone"), dict) else {}
    if not _liste(zone.get("villes")):
        out.append("zone.villes : au moins une ville, chacune sur une ligne")
    for cle in ("pays", "langue"):
        if not re.fullmatch(r"[a-z]{2}", _texte(zone.get(cle))):
            out.append(f"zone.{cle} : deux lettres minuscules (be, fr, ch…)")
    if _texte(p.get("taille")) not in TAILLES:
        out.append(f"taille : {', '.join(TAILLES)}")
    cibles = p.get("cibles") if isinstance(p.get("cibles"), list) else []
    if not 1 <= len(cibles) <= MAX_CIBLES:
        out.append(f"cibles : de 1 à {MAX_CIBLES}")
    vus = set()
    for c in cibles:
        c = c if isinstance(c, dict) else {}
        cid = _texte(c.get("id"))
        ou = f"cible {cid or '?'}"
        if not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", cid) or len(cid) > 40 or cid in vus:
            out.append(f"{ou} : id unique en minuscules, chiffres et tirets")
        vus.add(cid)
        for cle in ("nom", "pourquoi"):
            if not _texte(c.get(cle), 300):
                out.append(f"{ou} : {cle} manquant")
        if not 1 <= len(_liste(c.get("recherches"))) <= 5:
            out.append(f"{ou} : recherches, de 1 à 5 métiers tels qu'on les tape dans Google Maps")
        if any(x.lstrip().startswith("-") for x in _liste(c.get("recherches"))):
            out.append(f"{ou} : une recherche ne commence pas par un tiret")
        if c.get("exclure") and not _liste(c["exclure"]):
            out.append(f"{ou} : exclure, une liste de mots, par exemple [\"quick\"]")
        if not _liste(c.get("categories")) or any(len(plat(m)) < 3 for m in _liste(c.get("categories"))):
            out.append(f"{ou} : categories, les mots que Google emploie pour ce métier (3 lettres au moins)")
        angles = c.get("angles") if isinstance(c.get("angles"), list) else []
        if not angles:
            out.append(f"{ou} : au moins un angle")
        for i, a in enumerate(angles, 1):
            a, la = a if isinstance(a, dict) else {}, f"{ou}, angle {i}"
            service, signe, outil = (_texte(a.get(k)) for k in ("service", "signe", "outil"))
            if service not in services:
                out.append(f"{la} : service inconnu ({service or '?'})")
            if signe not in sig:
                out.append(f"{la} : signe inconnu ({signe or '?'}), voir la commande « signes »")
            elif sig[signe].get("outil") and outil not in solutions.tool_names():
                out.append(f"{la} : outil inconnu ({outil or '?'}), écrit exactement comme dans scripts/solutions.json")
            pts = a.get("points")
            if isinstance(pts, bool) or not isinstance(pts, int) or not 40 <= pts <= 90:
                out.append(f"{la} : points, un nombre de 40 à 90")
            _phrase(f"{la}, question", a.get("question"), out, question=True)
    return out


def empreinte(p, c):
    """Ce que l'utilisateur a approuvé : la cible, sa présentation et les services qu'elle propose."""
    contenu = {k: v for k, v in c.items() if k != "validee"}
    services = {a.get("service"): (p.get("services") or {}).get(a.get("service")) for a in c.get("angles", [])}
    brut = json.dumps([contenu, services, p.get("vous")], ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(brut.encode()).hexdigest()[:16]


def validee(p, c):
    v = c.get("validee")
    return isinstance(v, dict) and v.get("empreinte") == empreinte(p, c)


def cible(p, cid):
    c = next((c for c in p["cibles"] if c["id"] == cid), None)
    if c is None:
        raise Erreur(f"Cible inconnue : {cid}. Cibles du profil : {', '.join(c['id'] for c in p['cibles'])}.")
    return c


def refus(chemin=None):
    """Les personnes qui ont demandé qu'on ne les contacte plus, une par ligne. Un fichier illisible arrête
    tout : mieux vaut ne pas chercher que d'écrire à quelqu'un qui a dit stop."""
    try:
        with open(chemin or REFUS, "rb") as f:
            brut = f.read()
    except FileNotFoundError:
        return []
    except OSError as e:
        raise Erreur(f"ne-pas-contacter.txt est illisible : {e}") from None
    try:
        texte = brut.decode("utf-8-sig")
    except UnicodeDecodeError:  # enregistré par un éditeur Windows ancien
        texte = brut.decode("cp1252", "replace")
    return [x.strip() for x in texte.splitlines() if x.strip()]


def refuser(valeur):
    """Ajoute une ligne et écarte aussitôt cette entreprise des listes et des pages déjà faites.
    -> (nombre d'entreprises écartées, fichiers à fermer pour finir)"""
    import page
    import scrape
    import score
    valeur = " ".join(valeur.split())
    connus = refus()
    if valeur not in connus:
        with open(REFUS, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(connus + [valeur]) + "\n")
    vus, dossiers, ouverts = set(), set(), []
    for chemin in sorted(glob.glob(os.path.join(glob.escape(SORTIES), "*", "*.csv"))):
        try:
            rows = scrape.load_rows(chemin)
        except (OSError, ValueError):
            continue
        pris = [r for r in rows if score.refuse(r, [valeur])]
        if not pris or "priorite" not in rows[0]:
            continue
        for r in pris:
            vus.add((r.get("title"), r.get("phone")))
            r.update(dict.fromkeys(score.FIELDS, ""), priorite=score.HORS, score=0, raison=score.STOP)
        try:
            score.enregistrer(chemin, sorted(rows, key=lambda r: r["priorite"] == score.HORS))
            dossiers.add(os.path.dirname(chemin))
        except OSError:
            ouverts.append(chemin)
    for d in dossiers:
        try:
            page.refaire(d, lire())
        except (OSError, Erreur) as e:
            ouverts.append(f"{os.path.join(d, 'messages.html')} ({e})")
    return len(vus), ouverts


def etat():
    try:
        p = lire()
    except Erreur as e:
        return {"profil": False, "detail": str(e)}
    f = fautes(p)
    out = {"profil": True, "correct": not f, "fautes": f[:12]}
    if not f:
        out.update(prenom=p["vous"]["prenom"], zone=p["zone"], taille=p["taille"], services=[s["nom"] for s in p["services"].values()],
                   cibles_validees=[c["id"] for c in p["cibles"] if validee(p, c)],
                   cibles_a_valider=[c["id"] for c in p["cibles"] if not validee(p, c)])
    return out


def apercu(p):
    """Ce que l'utilisateur doit approuver : ses cibles, et un message d'exemple pour chacune."""
    import score
    sig, lignes = signes()["signes"], []
    for c in p["cibles"]:
        lignes += [f"## {c['nom']}" + ("  (déjà validée)" if validee(p, c) else ""), f"Pourquoi : {c['pourquoi']}",
                   f"Recherche Google Maps : {', '.join(c['recherches'])} · {', '.join(p['zone']['villes'])}", "Ce qui fait un bon prospect :"]
        angles = sorted(c["angles"], key=lambda a: -a["points"])
        for a in angles:
            nom = sig[a["signe"]]["nom"].replace("à nommer dans « outil »", str(a.get("outil")))
            lignes += [f"  - {nom} → {p['services'][a['service']]['nom']}", f"    Question posée : {a['question']}"]
        for sid in dict.fromkeys(a["service"] for a in angles):
            lignes.append(f"Proposition « {p['services'][sid]['nom']} » : {p['services'][sid]['proposition']}")
        m = score.messages(p, angles[0], score.exemple(angles[0]))
        lignes += ["Exemple de message (entreprise inventée) :", "", f"  Objet : {m['objet']}", ""]
        lignes += ["  " + x for x in m["message"].split("\n")] + [""]
    return "\n".join(lignes)


def main(argv):
    if not argv or argv[0] not in ("etat", "signes", "verifier", "apercu", "valider", "refus"):
        sys.exit(__doc__)
    action, reste = argv[0], argv[1:]
    if action == "etat":
        return print(json.dumps(etat(), ensure_ascii=False))
    if action == "signes":
        for nom, s in signes()["signes"].items():
            print(f"{nom} : {s['nom']}" + (f" · écrit au prospect : « {s['constat']} »" if s["constat"] else ""))
        return
    if action == "refus":
        if len(reste) != 1 or len(plat(reste[0])) < 4:
            sys.exit('✗ Donnez un e-mail, un site, un téléphone ou un nom entre guillemets.')
        try:
            n, ouverts = refuser(reste[0])
        except (Erreur, OSError) as e:
            sys.exit(f"✗ {e}")
        print("✓ Noté dans ne-pas-contacter.txt.")
        print(f"  {n} entreprise(s) écartée(s) de vos listes, et des prochaines." if n else
              "  ⚠ Aucune entreprise de vos listes ne correspond. Donnez plutôt son e-mail, son téléphone ou son nom exact.")
        for x in ouverts:
            print(f"  ⚠ À refaire après avoir fermé ce fichier : {x}")
        return None
    try:
        p = lire()
        f = fautes(p)
        if f:
            sys.exit("✗ profil.json à corriger :\n" + "\n".join("  - " + x for x in f))
        if action == "verifier":
            return print("✓ Profil correct.")
        if action == "apercu":
            return print(apercu(p))
        if not reste:
            sys.exit("✗ Nommez les cibles que l'utilisateur a approuvées.")
        for c in [cible(p, cid) for cid in reste]:
            c["validee"] = {"le": datetime.date.today().isoformat(), "empreinte": empreinte(p, c)}
        ecrire(p)
        print(f"✓ Cibles validées : {', '.join(c['id'] for c in p['cibles'] if validee(p, c))}")
    except Erreur as e:
        sys.exit(f"✗ {e}")


if __name__ == "__main__":
    main(sys.argv[1:])
