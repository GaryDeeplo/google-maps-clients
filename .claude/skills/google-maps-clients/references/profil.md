# Écrire profil.json

Le fichier est à la racine du dossier et reste sur l'ordinateur de l'utilisateur. `python scripts/profil.py verifier` dit
précisément ce qui manque.

## Format

```json
{
  "vous": {
    "prenom": "Julie",
    "entreprise": "Studio Exemple",
    "presentation": "Je suis photographe culinaire à Namur.",
    "signature": ""
  },
  "services": {
    "photos": {
      "nom": "Photos de plats et de salle",
      "proposition": "Je photographie vos plats et votre salle pendant une demi-journée."
    }
  },
  "zone": {"villes": ["Namur"], "pays": "be", "langue": "fr"},
  "taille": "etablies",
  "cibles": [
    {
      "id": "restaurants",
      "nom": "Restaurants",
      "pourquoi": "Une carte se choisit d'abord avec les yeux, et leurs photos vieillissent vite.",
      "recherches": ["restaurant", "brasserie"],
      "categories": ["restaurant", "brasserie", "bistro*", "pizzeria"],
      "exclure": ["quick", "mcdonald's"],
      "angles": [
        {"service": "photos", "signe": "reseau_social", "points": 75, "question": "Les photos de cette page sont-elles récentes ?"},
        {"service": "photos", "signe": "beaucoup_avis", "points": 65, "question": "Vos photos donnent-elles autant envie que vos avis ?"}
      ]
    }
  ]
}
```

- `entreprise` et `signature` sont facultatifs. Sans `signature`, le prénom et l'entreprise signent.
- `zone.langue` est la langue des fiches Google (`nl` en Flandre). Écrivez alors `recherches` et `categories` dans cette langue.
- `taille` : `etablies`, `petites` ou `toutes`.
- `recherches` : ce qu'on taperait dans Google Maps, sans la ville. Deux suffisent souvent.
- `categories` : les mots que Google emploie pour ce métier. Tout le reste est écarté. Un mot vaut au singulier et au
  pluriel en « s » ou « x », sans accents ; `coiff*` accepte coiffeur et coiffure, `medic*` médical et médicaux. Pensez aux métiers voisins : un hôtel peut être rangé
  sous « Chambre d'hôtes » ou « Maison d'hôtes ».
- `exclure` : enseignes nationales, concurrents, clients actuels.
- `points`, de 40 à 90 : la force du besoin. 80 = besoin évident et urgent ; 65 = bonne raison d'écrire ; 50 = le métier seul.
- `outil` : seulement avec le signe `utilise`, par exemple `"outil": "Shopify"` pour une spécialiste de Shopify. Le nom
  s'écrit exactement comme dans `scripts/solutions.json`.
- N'écrivez jamais `validee` : seule la commande `valider` le fait, après l'accord de l'utilisateur.

## Choisir les cibles

Partez du service, pas du métier de la cible : **quand est-ce que quelqu'un a besoin de ça, et à quoi ça se voit ?**

| Il sait faire | Cibles possibles | Signes utiles |
|---|---|---|
| Sites web | commerces, artisans, praticiens | `pas_de_site`, `reseau_social`, `plateforme`, `pas_mobile`, `site_date`, `site_en_panne` |
| Réseaux sociaux, photo, vidéo | restaurants, hôtels, salons, boutiques | `pas_instagram`, `reseau_social`, `site_date`, `beaucoup_avis` |
| Publicité en ligne | commerces déjà actifs, cliniques, garages | `fait_de_la_pub`, `pas_de_mesure`, `beaucoup_avis` |
| Prise de rendez-vous, automatisation | salons, praticiens, restaurants | `pas_de_reservation`, `pas_de_chat`, `plusieurs_outils` |
| Boutique en ligne, logistique | commerces, producteurs | `pas_de_vente_en_ligne`, `vend_en_ligne`, `utilise` |
| Avis, accueil, formation à la vente | restaurants, garages, hôtels | `note_basse`, `peu_avis` |
| Nettoyage, travaux, comptabilité, traiteur, espaces verts | cabinets, bureaux, copropriétés, salles | `metier_seul`, `beaucoup_avis` |

Prévoyez deux à quatre angles par cible, dont un large (`beaucoup_avis` ou `metier_seul`), sinon peu d'entreprises auront un
message. Évitez les cibles qui n'ont pas de fiche Google, et les réseaux où tout se décide au siège.

## Écrire les phrases

Le message s'assemble ainsi : un fait observé (écrit par le programme), `presentation`, `proposition`, `question`, signature,
puis une ligne qui permet de refuser. Il manque donc quatre phrases, courtes et à la première personne :

- `presentation` : qui il est, sans superlatif. « Je suis photographe culinaire à Namur. »
- `proposition` : ce qu'il ferait pour eux, concrètement, avec ses mots. Aucun chiffre, prix ou délai qu'il n'a pas donné.
- `question` : à la portée du patron, sans piège, en lien direct avec le fait. « Qui s'occupe de vos photos aujourd'hui ? »
  Elle doit aussi se comprendre au téléphone.

Vouvoyez. Pas de reproche (« votre site est vieux »), pas de « vous n'avez pas », pas de fausse urgence, pas de flatterie,
pas de « je me permets de », pas de « n'hésitez pas ».
