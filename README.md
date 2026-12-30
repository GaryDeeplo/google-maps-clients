# Google Maps Clients : trouve tes clients, avec le message à leur envoyer

Un skill gratuit créé par **[Deeplo](https://www.deeplo.be)**, agence IA, logiciel et marketing en Belgique.
[Site](https://www.deeplo.be) · [LinkedIn](https://www.linkedin.com/company/deeplo) · [Instagram](https://www.instagram.com/deeplo.be/) · [YouTube](https://www.youtube.com/@gary.deeplo) · [TikTok](https://www.tiktok.com/@gary_deeplo)

Un skill pour **Claude Code** qui trouve des clients près de chez vous. Il vous demande ce que vous savez faire, propose
des cibles que vous validez, cherche ces entreprises sur Google Maps dans votre zone, regarde leur site, puis vous donne une
liste classée et **un message d'approche pour chacune**.

Pour tous les métiers : photographe, nettoyage, comptable, traiteur, créateur de sites, coach, artisan…

## Ce que ça donne

```
P1  89   Restaurant A   1 240 avis, note 4,3 ; aucun lien vers Instagram sur le site
P1  80   Hôtel B        860 avis, note 4,5 ; le bas du site indique encore 2021
```

> Bonjour,
>
> Votre fiche Google affiche 860 avis et une note de 4,5. Le bas de votre site indique encore 2021.
>
> Je suis photographe à Namur. Je photographie vos chambres et votre salle pendant une demi-journée.
>
> Vos photos datent-elles de la même époque ?

Tout arrive dans une page à ouvrir dans votre navigateur, avec un bouton pour copier chaque message, et dans des fichiers
pour Excel.

## Installation

Il vous faut [Claude Code](https://claude.com/claude-code) et Python 3.9 ou plus récent. Aucune clé, aucun abonnement en plus.

1. Cliquez sur **Code → Download ZIP** en haut de cette page, puis décompressez le dossier.
2. Ouvrez ce dossier dans Claude Code.
3. Envoyez : `Lis INSTALL.md et installe tout.`
4. Tapez `/google-maps-clients`.

## Comment ça se passe

| Étape | Vous | Claude |
|---|---|---|
| 1. Vos compétences | racontez ce que vous faites, en deux ou trois phrases | pose quelques questions à choix |
| 2. Vos cibles | **gardez ou refusez chaque cible** et corrigez le ton | propose 3 à 5 cibles, avec un message d'exemple |
| 3. La recherche | patientez une à deux minutes par cible et par ville | cherche, lit les sites et classe |
| 4. Les messages | relisez, ajustez et envoyez vous-même | prépare tout, n'envoie rien |

Ensuite, dites simplement : « donne-m'en d'autres », « cherche aussi à Liège », « ajoute les hôtels », ou « cette personne ne
veut plus être contactée ».

## Bon à savoir

- **Le classement** : P1 en premier. Une entreprise monte quand elle a de l'activité *et* un besoin visible. C'est une aide pour
  choisir par qui commencer, pas une vérité.
- **« Pas trouvé » ne veut pas dire « il n'y en a pas ».** Le programme peut mal voir. Ouvrez le site avant d'écrire.
- **Vos données restent sur votre ordinateur** : votre profil et vos listes ne partent pas sur GitHub. Claude lit ce que vous lui
  écrivez, comme dans toute conversation.
- **La loi** : dire qui vous êtes et permettre de refuser, toujours. Les messages préparés contiennent les deux. En Belgique, un e-mail publicitaire sans accord préalable
  n'est permis que vers l'adresse impersonnelle d'une société (info@, contact@). Chaque adresse est signalée dans la page.
  Vérifiez la règle de votre pays : ceci n'est pas un conseil juridique.
- **Google** n'autorise pas la collecte automatique dans ses conditions d'utilisation. Vous utilisez cet outil sous votre
  responsabilité. À petite échelle, le risque habituel est un blocage temporaire de votre connexion.
- **Testé sous Windows 11.** Le moteur est prévu pour Mac et Linux, mais cette version n'y a pas encore été essayée.

Une question, un problème ? Ouvrez une « Issue » sur cette page.

## Qui est derrière

**[Deeplo](https://www.deeplo.be)** crée des sites, des logiciels et des automatisations avec l'IA pour les entreprises.

| | |
|---|---|
| Site | [deeplo.be](https://www.deeplo.be) |
| LinkedIn | [Deeplo](https://www.linkedin.com/company/deeplo) |
| Instagram | [@deeplo.be](https://www.instagram.com/deeplo.be/) et [@gary.deeplo](https://www.instagram.com/gary.deeplo/) |
| YouTube | [@gary.deeplo](https://www.youtube.com/@gary.deeplo) |
| TikTok | [@gary_deeplo](https://www.tiktok.com/@gary_deeplo) |

## Licence et crédits

Projet indépendant, sans lien avec Google. Licence MIT : utilisez-le, modifiez-le, partagez-le. Le moteur de recherche vient de
[Google Maps Scraper Kit](https://github.com/Mahanaicoach/google-maps-scraper-kit) 2.3.2, de Mahan. Détails : [CREDITS.md](CREDITS.md).
