#!/usr/bin/env python3
"""La page à ouvrir dans le navigateur : les meilleurs prospects de chaque liste, avec leur message à copier.

Tout le texte venu de Google ou des sites est échappé, et seuls les liens http(s) sont cliquables.
"""
import glob, html, os, re, sys, urllib.parse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import profil, score  # noqa: E402

REGLES = {
    "be": "En Belgique, un e-mail publicitaire sans accord préalable n'est permis que vers l'adresse impersonnelle d'une société "
          "(info@, contact@). Une adresse au nom d'une personne, ou celle d'un indépendant, demande son accord d'abord. "
          "Avant d'appeler, consultez la liste « Ne m'appelez plus ».",
    "fr": "En France, vous pouvez écrire à un professionnel si votre offre concerne son métier, à condition de dire qui vous êtes "
          "et de lui permettre de refuser simplement.",
}
AUTRE_PAYS = "Vérifiez la règle de votre pays sur la prospection par e-mail et par téléphone avant d'envoyer quoi que ce soit."

STYLE = """
:root{color-scheme:light dark;--fond:#f6f5f2;--carte:#fff;--encre:#1d1c1a;--doux:#66625b;--trait:#dedad2;--fort:#1f5f4a}
@media(prefers-color-scheme:dark){:root{--fond:#171614;--carte:#211f1d;--encre:#efece6;--doux:#a8a299;--trait:#3a3733;--fort:#7fc9ad}}
*{box-sizing:border-box}body{margin:0;background:var(--fond);color:var(--encre);font:16px/1.55 system-ui,sans-serif}
main{max-width:860px;margin:0 auto;padding:40px 20px 80px}h1{font-size:28px;line-height:1.2;margin:0 0 8px}
h2{font-size:21px;margin:48px 0 4px}p{margin:0 0 12px}.doux{color:var(--doux);font-size:14.5px}
.rappel{border:1px solid var(--trait);border-radius:10px;padding:14px 16px;margin:20px 0;font-size:14.5px}
article{background:var(--carte);border:1px solid var(--trait);border-radius:10px;padding:18px 20px;margin:14px 0}
h3{font-size:18px;margin:0;overflow-wrap:anywhere}.tete{display:flex;gap:12px;justify-content:space-between;align-items:baseline}
.note{color:var(--fort);font-weight:650;white-space:nowrap}.liens{display:flex;flex-wrap:wrap;gap:4px 18px;margin:8px 0;font-size:14.5px}
a{color:var(--fort);overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;margin:8px 0;padding:14px;border:1px solid var(--trait);border-radius:8px}
details{margin-top:12px}summary{cursor:pointer;font-size:14.5px}button{font:inherit;font-size:14.5px;padding:8px 14px;border-radius:8px;border:1px solid var(--fort);background:none;color:var(--fort);cursor:pointer}
button:focus-visible,a:focus-visible,summary:focus-visible{outline:2px solid var(--fort);outline-offset:2px}
"""
SCRIPT = """
document.addEventListener('click', async e => {
  const b = e.target.closest('button[data-copie]'); if (!b) return;
  const t = document.getElementById(b.dataset.copie).textContent, avant = b.textContent;
  try { await navigator.clipboard.writeText(t); }
  catch { const z = document.createElement('textarea'); z.value = t; document.body.append(z); z.select(); document.execCommand('copy'); z.remove(); }
  b.textContent = 'Copié'; setTimeout(() => b.textContent = avant, 1500);
});
"""


def _lien(url, texte):
    url = str(url or "")
    if not re.match(r"https?://", url, re.I):
        return ""
    return f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener noreferrer">{html.escape(texte)}</a>'


def carte(r, n):
    e = lambda v: html.escape(str(v or ""))
    tel = re.sub(r"[^\d+]", "", r.get("phone") or "")
    liens = [f'<a href="tel:{tel}">{e(r["phone"])}</a>' if tel else ""]
    if r.get("contact_email"):
        lien = "mailto:" + urllib.parse.quote(r["contact_email"], safe="@") + "?" + urllib.parse.urlencode(
            {"subject": r["objet"], "body": r["message"].replace("\n", "\r\n")}, quote_via=urllib.parse.quote)
        liens.append(f'<a href="{html.escape(lien, quote=True)}">{e(r["contact_email"])}</a> ({e(r["type_email"])})')
    site = str(r.get("website") or "")
    liens += [_lien(site if "//" in site else "http://" + site if site else "", "Voir le site"), _lien(r.get("link"), "Fiche Google"),
              _lien(r.get("instagram"), "Instagram"), _lien(r.get("facebook"), "Facebook")]
    mail = ("m", f'<p><strong>Objet :</strong> {e(r["objet"])}</p>', r["message"], "Copier l'e-mail")
    court = ("c", "", r["message_court"], "Copier la version courte")

    def bloc(v):
        return f'{v[1]}<pre id="{v[0]}{n}">{e(v[2])}</pre><button type="button" data-copie="{v[0]}{n}">{v[3]}</button>'
    return f"""<article><div class="tete"><h3>{e(r["title"])}</h3><span class="note">{e(r["priorite"])} · {e(r["score"])}/100</span></div>
<p class="doux">{e(r.get("category"))}{" · " if r.get("category") else ""}{e(r["raison"])}</p>
<div class="liens">{"".join(f"<span>{x}</span>" for x in liens if x)}</div>
<p class="doux">À proposer : {e(r["service"])}</p>
{bloc(mail) if r.get("contact_email") else bloc(court)}
<details><summary>{"Version courte, pour un message privé, un formulaire ou un appel" if r.get("contact_email") else "Version e-mail, si vous trouvez son adresse"}</summary>
{bloc(court) if r.get("contact_email") else bloc(mail)}</details></article>"""


def choisir(rows, combien, vus):
    """Les meilleures lignes qui ont un message, sans répéter une entreprise déjà montrée."""
    out = []
    for r in rows:
        cle = r.get("link") or (r.get("title"), r.get("phone"))
        if r.get("message") and r.get("priorite") != score.HORS and cle not in vus and len(out) < combien:
            vus.add(cle)
            out.append(r)
    return out


def ecrire(chemin, listes, pays, combien=20):
    """listes = [(titre, nom du fichier CSV, lignes triées)]. Rend le nombre de prospects montrés."""
    corps, vus, n = [], set(), 0
    for titre, fichier, rows in listes:
        choix = choisir(rows, combien, vus)
        corps.append(f'<h2>{html.escape(titre)}</h2><p class="doux">{len(choix)} prospect{"s" * (len(choix) > 1)} ici, {len(rows)} entreprises dans '
                     f'<a href="{html.escape(urllib.parse.quote(fichier), quote=True)}">{html.escape(fichier)}</a></p>')
        for r in choix:
            n += 1
            corps.append(carte(r, n))
        if not choix:
            corps.append("<p>Aucun prospect avec un message dans cette liste.</p>")
    doc = f"""<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Vos prospects et leurs messages</title><style>{STYLE}</style></head><body><main><h1>Vos prospects et leurs messages</h1>
<p class="doux">Les meilleurs d'abord. Rien n'est envoyé : relisez, ajustez, puis envoyez vous-même.</p>
<div class="rappel"><p>{html.escape(REGLES.get(pays, AUTRE_PAYS))}</p><p style="margin:0">Quelqu'un répond « stop » ? Dites-le à Claude : il ne reviendra plus dans vos listes.
Quand la raison dit « à vérifier », ouvrez le site avant d'écrire.</p></div>
{"".join(corps)}</main><script>{SCRIPT}</script></body></html>"""
    with open(chemin, "w", encoding="utf-8", newline="\n") as f:
        f.write(doc)
    return n


def refaire(dossier, p, combien=20):
    """messages.html d'un dossier de résultats, refaite depuis ses listes. -> (chemin, nombre de prospects)"""
    import listes as fichiers
    villes, noms = {profil.plat(v).replace(" ", "-"): v for v in p["zone"]["villes"]}, {c["id"]: c["nom"] for c in p["cibles"]}
    listes = []
    for f in glob.glob(os.path.join(glob.escape(dossier), "*_*.csv")):
        cid, _, lieu = os.path.basename(f)[:-4].partition("_")
        listes.append((list(noms).index(cid) if cid in noms else len(noms), f"{noms.get(cid, cid)}, {villes.get(lieu) or lieu.replace('-', ' ').title()}",
                       os.path.basename(f), fichiers.charger(f)))
    listes = [x[1:] for x in sorted(listes, key=lambda x: x[:3])]
    chemin = os.path.join(dossier, "messages.html")
    return chemin, ecrire(chemin, listes, p["zone"]["pays"], combien)
