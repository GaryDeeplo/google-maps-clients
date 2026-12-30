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
2. **Navigateur** : il faut Chrome, Edge, Brave ou Chromium, dans sa version habituelle. Windows a déjà Edge. Absent : proposez d'installer
   Chrome. Pendant une recherche, une fenêtre à part reste ouverte, sans toucher au profil de l'utilisateur.
3. **Vérifier** : `python scripts/test_profil.py`, `python scripts/test_solutions.py` et `python scripts/test_moteur.py` doivent finir
   par `OK`.
4. Dites que c'est prêt, puis lancez le skill `google-maps-clients` : il commence par les questions de départ.

## Pannes courantes

- **Google freine cette connexion** : attendez quelques heures, puis cherchez moins de villes à la fois.
- **« Installez Chrome, Edge ou Brave »** : aucun navigateur trouvé. Installez-en un, puis relancez.
- **« fermez-le dans Excel »** : la liste est ouverte. Fermez-la, puis recommencez.
- **Accents illisibles sous Windows** : lancez avec `PYTHONUTF8=1`.
