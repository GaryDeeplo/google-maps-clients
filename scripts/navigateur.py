#!/usr/bin/env python3
"""Piloter un Chrome ordinaire, dans une fenêtre à part, avec la bibliothèque standard seulement.

    with navigateur.Navigateur() as nav:
        onglet = nav.onglet()
        onglet.aller("https://example.com")
        print(onglet.evaluer("document.title"))

Chrome tourne avec un profil temporaire neuf, jamais celui de l'utilisateur. Ce n'est pas le mode invisible : Google y cache
le nombre d'avis, et on ne fait pas passer ce mode pour un autre. La fenêtre n'est pas
réduite non plus : la liste s'y charge quatre fois moins vite. Sous Linux sans écran, il n'y a pas le choix. Il est lancé par un petit processus
gardien (ce même fichier) qui attend la fin de son entrée standard : quand le programme se termine, plante ou est
tué, le système ferme ce tuyau, et le gardien arrête Chrome puis efface le profil. Il n'y a qu'un chemin de sortie.
Le gardien est lancé par un intermédiaire qui s'arrête aussitôt : « tuer le programme et ses enfants » ne l'atteint pas.

Le dialogue suit le Chrome DevTools Protocol, sur une seule connexion WebSocket (RFC 6455) partagée par les onglets.
"""
import base64, glob, hashlib, itertools, json, os, shutil, signal, socket, struct, subprocess, sys, tempfile, threading, time

ONGLETS = 4  # au plus, en parallèle
WINDOWS = os.name == "nt"
PREFIXE = "google-maps-clients-"  # nom des profils temporaires
# À part du terminal : un Ctrl+C ou une fenêtre fermée arrête le programme, pas le gardien, qui peut alors faire le ménage.
A_PART = {"creationflags": subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP} if WINDOWS else {"start_new_session": True}


class Absent(Exception):
    """Aucun navigateur utilisable sur cet ordinateur."""


class Erreur(Exception):
    """Chrome a refusé une commande, a dépassé son délai ou s'est arrêté."""


# ── Trouver le navigateur ─────────────────────────────────────────────────────
def _candidats():
    if WINDOWS:
        bases = [os.environ.get(v) for v in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData")]
        for suite in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe",
                      r"BraveSoftware\Brave-Browser\Application\brave.exe", r"Chromium\Application\chrome.exe"):
            for base in filter(None, bases):
                yield os.path.join(base, suite)
    elif sys.platform == "darwin":
        for nom in ("Google Chrome", "Microsoft Edge", "Brave Browser", "Chromium"):
            for base in ("/Applications", os.path.expanduser("~/Applications")):
                yield f"{base}/{nom}.app/Contents/MacOS/{nom}"
    else:
        for nom in ("google-chrome", "google-chrome-stable", "microsoft-edge", "microsoft-edge-stable", "brave-browser",
                    "chromium", "chromium-browser"):
            yield shutil.which(nom) or ""


def trouver():
    """Le chemin du premier navigateur trouvé."""
    for chemin in _candidats():
        if os.path.isfile(chemin):
            return chemin
    raise Absent("Aucun navigateur trouvé. Installez Chrome, Edge ou Brave, puis relancez.")


# ── WebSocket, juste ce que Chrome demande ────────────────────────────────────
class _Prise:
    def __init__(self, port, chemin):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=10)
        cle = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall((f"GET {chemin} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                        f"Sec-WebSocket-Key: {cle}\r\nSec-WebSocket-Version: 13\r\n\r\n").encode())
        self.f = self.s.makefile("rb")
        statut, accord = self.f.readline(), ""
        while True:
            ligne = self.f.readline().decode("latin-1").strip()
            if not ligne:
                break
            nom, _, valeur = ligne.partition(":")
            if nom.lower() == "sec-websocket-accept":
                accord = valeur.strip()
        attendu = base64.b64encode(hashlib.sha1((cle + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest()).decode()
        if b" 101 " not in statut or accord != attendu:
            raise OSError("connexion WebSocket refusée")
        self.s.settimeout(None)  # la lecture attend dans son propre fil ; les délais sont comptés par l'appelant
        self.verrou = threading.Lock()

    def envoyer(self, donnees, code=1):
        n, masque = len(donnees), os.urandom(4)
        taille = struct.pack("!B", 128 | n) if n < 126 else struct.pack("!BH", 254, n) if n < 65536 else struct.pack("!BQ", 255, n)
        cache = bytes(o ^ masque[i & 3] for i, o in enumerate(donnees))
        with self.verrou:
            self.s.sendall(bytes([128 | code]) + taille + masque + cache)

    def _lire(self, n):
        bloc = self.f.read(n)
        if len(bloc) < n:
            raise OSError("connexion fermée")
        return bloc

    def recevoir(self):
        """Le prochain message complet. Lève OSError quand la connexion est finie."""
        morceaux = []
        while True:
            tete, n = self._lire(2)
            n &= 127
            if n > 125:
                n = struct.unpack("!H", self._lire(2))[0] if n == 126 else struct.unpack("!Q", self._lire(8))[0]
            code, bloc = tete & 15, self._lire(n)
            if code == 8:
                raise OSError("connexion fermée")
            if code == 9:  # ping : répondre pong
                self.envoyer(bloc, 10)
            elif code < 3:
                morceaux.append(bloc)
                if tete & 128:
                    return b"".join(morceaux)

    def fermer(self):
        try:
            self.s.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.s.close()


# ── Le navigateur ─────────────────────────────────────────────────────────────
class Navigateur:
    def __init__(self):
        self.chrome = trouver()
        self.gardien = self.prise = self.profil = None
        self.numeros, self.attentes, self.onglets = itertools.count(1), {}, {}
        self.etat = threading.Condition()  # protège attentes et événements, et réveille ceux qui attendent
        self.mort = False

    def __enter__(self):
        try:
            self._lancer()
        except BaseException:
            self.fermer()
            raise
        return self

    def __exit__(self, *_):
        self.fermer()

    def _lancer(self):
        for vieux in glob.glob(os.path.join(glob.escape(tempfile.gettempdir()), PREFIXE + "*")):
            try:
                if time.time() - os.path.getmtime(vieux) > 86400:  # resté d'un ordinateur éteint en plein travail
                    shutil.rmtree(vieux, ignore_errors=True)
            except OSError:
                pass  # effacé entre-temps par son gardien
        self.profil = tempfile.mkdtemp(prefix=PREFIXE)
        sans_ecran = sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))
        options = ["--headless=new"] * sans_ecran + ["--disable-backgrounding-occluded-windows", "--remote-debugging-port=0", "--remote-debugging-address=127.0.0.1", "--user-data-dir=" + self.profil,
                   "--no-first-run", "--no-default-browser-check", "--disable-extensions", "--disable-sync", "--disable-breakpad",
                   "--disable-background-networking", "--disable-component-update", "--disable-domain-reliability", "--mute-audio",
                   "--disable-background-timer-throttling", "--disable-renderer-backgrounding", "--window-size=1300,1000", "about:blank"]
        self.gardien = subprocess.Popen([sys.executable, os.path.abspath(__file__), "lancer", self.profil, self.chrome] + options, stdin=subprocess.PIPE,
                                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **A_PART)
        self.prise = self._connecter(time.monotonic() + 30)
        threading.Thread(target=self._ecouter, daemon=True).start()

    def _connecter(self, fin):
        """Chrome choisit un port libre et l'écrit dans son profil, avec l'adresse de la connexion."""
        annonce = os.path.join(self.profil, "DevToolsActivePort")
        while time.monotonic() < fin and os.path.isdir(self.profil):  # effacé : le gardien n'a pas pu lancer Chrome
            try:
                with open(annonce, encoding="ascii") as f:
                    port, chemin = f.read().split()
                return _Prise(int(port), chemin)
            except (OSError, ValueError):
                time.sleep(0.05)
        raise Erreur("Le navigateur n'a pas démarré.")

    def _ecouter(self):
        try:
            while True:
                message = json.loads(self.prise.recevoir().decode("utf-8", "replace"))
                with self.etat:
                    if "id" in message:
                        if message["id"] in self.attentes:
                            self.attentes[message["id"]] = message
                    elif message.get("sessionId") in self.onglets:
                        self.onglets[message["sessionId"]]._evenement(message["method"], message.get("params") or {})
                    self.etat.notify_all()
        except (OSError, ValueError):
            pass  # connexion finie
        finally:
            self.prise.f.close()
            with self.etat:
                self.mort = True
                self.etat.notify_all()

    def patienter(self, vrai, delai):
        """Attend que vrai() le soit. Par petits morceaux : sous Windows, Ctrl+C n'interrompt pas une longue attente."""
        fin = time.monotonic() + delai
        while not vrai() and time.monotonic() < fin:
            self.etat.wait(min(0.5, max(0.01, fin - time.monotonic())))

    def commande(self, methode, delai=15, session=None, **parametres):
        """Envoie une commande et rend sa réponse, ou lève Erreur au bout du délai."""
        numero, onglet = next(self.numeros), self.onglets.get(session)
        message = {"id": numero, "method": methode, "params": parametres}
        if session:
            message["sessionId"] = session
        with self.etat:
            self.attentes[numero] = None
        try:
            self.prise.envoyer(json.dumps(message).encode())
            with self.etat:
                self.patienter(lambda: self.attentes[numero] or self.mort or (onglet and onglet.plante), delai)
                reponse = self.attentes[numero]
        except OSError:
            reponse = None
        finally:
            with self.etat:
                del self.attentes[numero]
        if reponse is None:
            raise Erreur("Le navigateur s'est arrêté." if self.mort else f"{methode} : pas de réponse")
        if "error" in reponse:
            raise Erreur(f"{methode} : {reponse['error'].get('message', 'refusé')}")
        return reponse.get("result") or {}

    def onglet(self, bloquer=()):
        """Un nouvel onglet. bloquer : les adresses à ne pas charger (images, polices), avec * pour joker."""
        with self.etat:
            if len(self.onglets) >= ONGLETS:
                raise Erreur(f"Pas plus de {ONGLETS} onglets à la fois.")
        cible = self.commande("Target.createTarget", url="about:blank")["targetId"]
        session = self.commande("Target.attachToTarget", targetId=cible, flatten=True)["sessionId"]
        o = Onglet(self, cible, session)
        with self.etat:
            self.onglets[session] = o
        for domaine in ("Page", "Runtime", "Network", "Inspector"):
            o.commande(domaine + ".enable")
        o.commande("Emulation.setFocusEmulationEnabled", enabled=True)  # un onglet au second plan charge comme celui de devant
        if bloquer:
            o.commande("Network.setBlockedURLs", urls=list(bloquer))
        return o

    def fermer(self):
        self.mort = True
        if self.prise:
            self.prise.fermer()
        if self.gardien:
            self.gardien.stdin.close()  # le signal de fin : le gardien arrête Chrome et efface le profil
            self.gardien.wait(20)
            fin = time.monotonic() + 20
            while os.path.exists(self.profil) and time.monotonic() < fin:
                time.sleep(0.05)
        elif self.profil:
            shutil.rmtree(self.profil, ignore_errors=True)
        self.gardien = self.profil = None


class Onglet:
    def __init__(self, nav, cible, session):
        self.nav, self.cible, self.session = nav, cible, session
        self.plante = self.charge = False
        self.freine = False  # un serveur a répondu « trop de demandes » (429) ou renvoyé vers la page de contrôle de Google

    def _evenement(self, nom, p):
        if nom == "Inspector.targetCrashed":
            self.plante = True
        elif nom == "Page.loadEventFired":
            self.charge = True
        elif nom == "Network.responseReceived":
            self.freine |= p["response"]["status"] == 429 or "google.com/sorry/" in p["response"]["url"]

    def commande(self, methode, delai=15, **parametres):
        if self.plante:
            raise Erreur("L'onglet a planté.")
        return self.nav.commande(methode, delai, self.session, **parametres)

    def aller(self, adresse, delai=30):
        """Ouvre une page et attend qu'elle soit chargée, au plus « delai » secondes."""
        self.charge = False
        r = self.commande("Page.navigate", delai, url=adresse)
        if r.get("errorText"):
            raise Erreur("Page inaccessible : " + r["errorText"])
        with self.nav.etat:
            self.nav.patienter(lambda: self.charge or self.plante or self.nav.mort, delai)
        if not self.charge:
            raise Erreur("La page n'a pas fini de se charger.")

    def evaluer(self, js, delai=15):
        """La valeur d'une expression JavaScript (texte, nombre, liste…)."""
        r = self.commande("Runtime.evaluate", delai, expression=js, returnByValue=True, awaitPromise=True)
        if r.get("exceptionDetails"):
            raise Erreur("Erreur dans la page")
        return r["result"].get("value")

    def attendre(self, js, delai=15):
        """Répète une expression jusqu'à une réponse vraie, qu'elle rend. Rien au bout du délai : None."""
        fin = time.monotonic() + delai
        while time.monotonic() < fin:
            try:
                valeur = self.evaluer(js, max(1, fin - time.monotonic()))
            except Erreur:
                if self.plante or self.nav.mort:
                    raise
                valeur = None  # la page est en train de changer
            if valeur:
                return valeur
            time.sleep(0.2)
        return None

    def fermer(self):
        with self.nav.etat:
            self.nav.onglets.pop(self.session, None)
        try:
            self.nav.commande("Target.closeTarget", 5, targetId=self.cible)
        except Erreur:
            pass


# ── Le gardien ────────────────────────────────────────────────────────────────
def _garder(profil, commande):
    """Lance Chrome, attend la fin du programme principal, arrête Chrome et efface son profil."""
    rien = subprocess.DEVNULL
    chrome = None
    try:
        chrome = subprocess.Popen(commande, stdin=rien, stdout=rien, stderr=rien, start_new_session=not WINDOWS)
        sys.stdin.buffer.read()
    finally:
        if chrome and WINDOWS:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(chrome.pid)], stdin=rien, stdout=rien, stderr=rien)
        elif chrome:
            try:
                os.killpg(chrome.pid, signal.SIGKILL)
            except OSError:
                pass
        if chrome:
            chrome.wait(10)
        for _ in range(200):  # Windows garde des fichiers verrouillés un instant après l'arrêt
            shutil.rmtree(profil, ignore_errors=True)
            if not os.path.exists(profil):
                break
            time.sleep(0.05)


if __name__ == "__main__":
    if sys.argv[1] == "lancer":
        subprocess.Popen([sys.executable, os.path.abspath(__file__), "garder"] + sys.argv[2:], stdin=sys.stdin, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, **A_PART)
    else:
        _garder(sys.argv[2], sys.argv[3:])
