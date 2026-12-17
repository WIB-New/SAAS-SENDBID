<?php
/**
 * Exemple complet — cycle de vie d'une photo produit e-commerce.
 *
 *   STORAGEHUB_API_KEY=shk_… STORAGEHUB_HMAC_SECRET=… php exemple-article.php
 */
require __DIR__ . '/StorageHubClient.php';

$sh = new StorageHubClient(
    getenv('STORAGEHUB_BASE_URL') ?: 'https://storagehub.aiforge.world',
    getenv('STORAGEHUB_API_KEY'),
    getenv('STORAGEHUB_HMAC_SECRET')
);

/* ── 1. Publication d'un article : upload des photos ─────────────────── */
$article = ['sku' => 'TSHIRT-BLEU-42', 'titre' => 'T-shirt bleu'];

$photo = $sh->uploadProductImage(
    '/tmp/photo-produit.jpg',           // fichier uploadé dans votre back-office
    ['sku' => $article['sku'], 'site' => 'ma-boutique'],
    'article-' . $article['sku']
);

echo "Photo uploadée : {$photo['file_id']}\n";
echo "URL publique   : {$photo['url']}\n";

// 2. Votre BDD stocke l'URL avec l'article
$articleBdd = $article + [
    'image_url'     => $photo['url'],            // <img src> — servie par StorageHub
    'image_thumb'   => $photo['thumbnail_url'],  // miniature pour les listes
    'storagehub_id' => $photo['file_id'],        // pour suppression future
];
print_r($articleBdd);

/* ── 3. Migration d'un catalogue existant ────────────────────────────── */
// $migre = $sh->uploadFromUrl('https://ancien-site.fr/img/prod1.jpg',
//                           'avatars', ['sku' => 'REF-OLD-1']);
// → StorageHub télécharge le fichier elle-même, retourne la nouvelle URL.

/* ── 4. Retrait de l'article ─────────────────────────────────────────── */
// $sh->delete($articleBdd['storagehub_id']);

/* ── 5. Document privé (ex: facture PDF) : URL signée temporaire ─────── */
// $facture = $sh->upload('/tmp/facture.pdf', 'receipts',
//                        ['order' => 'CMD-789']);
// $lien = $sh->signedUrl($facture['file_id'], 300);
// echo $lien['signed_url'];   // valide 5 min puis expire
