# StorageHub × E-commerce — Module d'intégration

Déportez le stockage et le serving des photos produits vers StorageHub :
votre serveur héberge le site, **les images sont stockées et servies par
StorageHub** — zéro octet sur votre hébergement.

```
Votre back-office            StorageHub              Vos visiteurs
─────────────────         ──────────────────      ──────────────────
upload photo ────────────→ stockage + URL    ┌──→ <img src="…"> servie
← public_url              publique permanente └──  directement depuis
en BDD de l'article                            StorageHub (pas de proxy)
```

## Prérequis

| Élément | Où l'obtenir |
|---|---|
| Compte StorageHub | `https://storagehub.aiforge.world/register` |
| `STORAGEHUB_API_KEY` (`shk_…`) | retournée à l'inscription, ou console → **Clés API** |
| `STORAGEHUB_HMAC_SECRET` | affiché **une seule fois** à la création de la clé |

> ⚠️ **Sécurité** : ces credentials vivent dans les variables
> d'environnement de **votre serveur**. Jamais dans le code front — un
> visiteur pourrait sinon uploader/supprimer à votre place. En production,
> la clé seule ne suffit pas : chaque requête est signée HMAC-SHA256
> (le client fourni s'en charge).

## Catégories de fichiers

| Catégorie | Usage e-commerce | URL |
|---|---|---|
| `avatars` | **Photos produits** | `url` publique permanente — `<img>` direct |
| `files` | fichiers génériques | URL signée temporaire |
| `receipts` | factures, reçus | URL signée temporaire |
| `kyc` | documents d'identité | URL signée temporaire |

## PHP (`php/StorageHubClient.php`)

```php
$sh = new StorageHubClient($baseUrl, $apiKey, $hmacSecret);

// Photo produit → URL publique
$p = $sh->uploadProductImage('/tmp/photo.jpg', ['sku' => 'REF-123']);
// $p['url'] → https://storagehub.aiforge.world/v1/public/avatars/<id>

// Catalogue existant → import depuis l'ancienne URL
$m = $sh->uploadFromUrl('https://ancien.fr/img/prod1.jpg');

// Suppression à la dépublication
$sh->delete($p['file_id']);

// Document privé → lien signé 5 min
$lien = $sh->signedUrl($factureId, 300)['signed_url'];
```

## Node.js (`node/storagehub-client.mjs`, Node ≥ 18)

```js
import StorageHubClient from './storagehub-client.mjs';
const sh = new StorageHubClient(baseUrl, apiKey, hmacSecret);

const p = await sh.uploadProductImage('/tmp/photo.jpg',
                                      { tags: { sku: 'REF-123' } });
// p.url → URL publique permanente

await sh.uploadFromUrl('https://ancien.fr/img/prod1.jpg');
await sh.delete(p.file_id);
const { signed_url } = await sh.signedUrl(factureId, 300);
```

## Réponses

Upload → `{ file_id, url, thumbnail_url, checksum, size, mime, public }`
Liste → `{ items: [...], total, page, pages }` (paginée : `page`, `limit`, `category`, `q`, `folder`, `sort`)

## Points d'attention

- **Plan** : le Gratuit (500 Mo, 5 Mo/fichier, 20 uploads/min) suffit pour
  tester ; un catalogue réel → **Pro (50 Go) ou Business**.
- **Miniatures** : `thumbnail_url` est fournie à l'upload pour les images.
- **Remplacement** : `replaces_file_id` crée une nouvelle version d'un
  fichier (les anciennes versions restent accessibles).
- **Erreurs** : `409` quota dépassé, `413` fichier trop gros, `415` type
  refusé, `429` rate-limit upload du plan.
- **Le client lève `RuntimeException`/`Error`** avec le détail de l'API —
  loggez-le, il contient le `request_id` pour le support.

## Fichiers

```
ecommerce/
├── README.md
├── php/
│   ├── StorageHubClient.php    ← la classe
│   └── exemple-article.php     ← cycle complet article
└── node/
    ├── storagehub-client.mjs   ← la classe
    └── exemple-article.mjs     ← cycle complet article
```
