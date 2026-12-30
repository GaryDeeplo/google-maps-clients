# Installation

> **Pour vous :** ouvrez ce dossier dans Claude Code et envoyez :
>
> ```
> Lis INSTALL.md et installe tout.
> ```
>
> Claude vérifie votre ordinateur et vous dit ce qui manque.

---

## Protocole pour l'agent

Vous exécutez, l'utilisateur ne recopie rien. N'installez rien sans son accord. Un outil absent n'est pas une erreur.

1. **Python 3.9 ou plus récent** : `python --version` (`python3 --version` sur Mac et Linux). Absent : proposez
   `winget install Python.Python.3.12` (Windows) ou `brew install python@3.13` (Mac), puis rouvrez le terminal.
   Aucun paquet Python à installer.
2. **Navigateur** : `python scripts/engine.py status`. « Not running » est normal. La ligne `Browser` nomme le Chrome, Edge ou
   Brave trouvé. Aucun : prévenez que la première recherche téléchargera un navigateur (environ 100 Mo).
3. **Vérifier** : `python scripts/test_profil.py` et `python scripts/test_solutions.py` doivent finir par `OK`, puis
   `python scripts/engine.py start` doit afficher « Engine running ». Arrêtez-le : `python scripts/engine.py stop`.
4. Dites que c'est prêt, puis lancez le skill `google-maps-clients` : il commence par les questions de départ.

## Pannes courantes

- **Port déjà pris** : copiez `.env.example` en `.env` et changez `SCRAPER_PORT`.
- **Google freine la connexion** (« unusual-traffic page ») : attendez quelques heures, puis cherchez moins de villes à la fois.
- **Le moteur ne démarre pas** : la raison est à la fin de `.engine/engine.log`.
- **Accents illisibles sous Windows** : lancez avec `PYTHONUTF8=1`.
