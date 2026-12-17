/**
 * Exemple complet — cycle de vie d'une photo produit e-commerce.
 *
 *   STORAGEHUB_API_KEY=shk_… STORAGEHUB_HMAC_SECRET=… node exemple-article.mjs
 */
import StorageHubClient from './storagehub-client.mjs';
import { writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';

const sh = new StorageHubClient(
  process.env.STORAGEHUB_BASE_URL ?? 'https://storagehub.aiforge.world',
  process.env.STORAGEHUB_API_KEY,
  process.env.STORAGEHUB_HMAC_SECRET,
);

/* ── 1. Publication d'un article : upload des photos ─────────────────── */
// Simulation : un fichier image local
const fakePhoto = path.join(os.tmpdir(), 'produit-demo.png');
// (en réel : le fichier uploadé par l'admin dans votre back-office)
await writeFile(fakePhoto, Buffer.from('89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63fcffff3f030005fe02fea72dd8be0000000049454e44ae426082', 'hex'));

const article = { sku: 'TSHIRT-BLEU-42', titre: 'T-shirt bleu' };

const photo = await sh.uploadProductImage(fakePhoto, {
  tags:    { sku: article.sku, site: 'ma-boutique' },
  ownerId: `article-${article.sku}`,
});

console.log('Photo uploadée :', photo.file_id);
console.log('URL publique   :', photo.url);
console.log('Miniature      :', photo.thumbnail_url);

// 2. Votre BDD stocke l'URL avec l'article
const articleEnBdd = {
  ...article,
  image_url:      photo.url,          // <img src> direct — servie par StorageHub
  image_thumb:    photo.thumbnail_url, // miniature pour les listes
  storagehub_id:  photo.file_id,       // pour suppression future
};
console.log('\nArticle enregistré :', articleEnBdd);

/* ── 3. Migration d'un catalogue existant (photos déjà en ligne) ────── */
// const migre = await sh.uploadFromUrl('https://ancien-site.fr/img/prod1.jpg',
//                                      { tags: { sku: 'REF-OLD-1' } });
// → StorageHub télécharge le fichier elle-même, retourne la nouvelle URL.

/* ── 4. Retrait de l'article : suppression du fichier ────────────────── */
// await sh.delete(articleEnBdd.storagehub_id);

/* ── 5. Document privé (ex: facture) : URL signée temporaire ─────────── */
// const facture = await sh.upload('/tmp/facture.pdf', 'receipts',
//                                 { tags: { order: 'CMD-789' } });
// const lien = await sh.signedUrl(facture.file_id, 300);
// console.log(lien.signed_url);   // valide 5 min puis expire
