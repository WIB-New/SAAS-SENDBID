/**
 * StorageHubClient — client Node.js 18+ pour l'API StorageHub.
 *
 * Usage typique e-commerce : votre serveur héberge le site, StorageHub
 * héberge et sert les photos produits (catégorie "avatars" → URL publique
 * permanente, utilisable directement dans <img src="...">).
 *
 *   import StorageHubClient from './storagehub-client.mjs';
 *   const sh = new StorageHubClient(
 *     'https://storagehub.aiforge.world',
 *     process.env.STORAGEHUB_API_KEY,
 *     process.env.STORAGEHUB_HMAC_SECRET,
 *   );
 *   const res = await sh.uploadProductImage('/tmp/photo.jpg', { sku: 'REF-123' });
 *   console.log(res.url);   // https://storagehub.../v1/public/avatars/<id>
 *
 * ⚠️ À exécuter UNIQUEMENT côté serveur — ne jamais exposer la clé/HMAC
 *    dans du code livré au navigateur.
 */
import { createHmac, createHash } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { basename } from 'node:path';

export default class StorageHubClient {
  constructor(baseUrl, apiKey, hmacSecret, { timeout = 60_000 } = {}) {
    if (!apiKey || !hmacSecret) {
      throw new Error('StorageHubClient: apiKey et hmacSecret requis');
    }
    this.baseUrl = baseUrl.replace(/\/+$/, '');
    this.apiKey = apiKey;
    this.hmacSecret = hmacSecret;
    this.timeout = timeout;
  }

  /* ──────────────────────────── Bas niveau ──────────────────────────── */

  /**
   * En-têtes d'authentification : X-API-Key + X-Timestamp + X-Signature.
   * Signature = HMAC_SHA256(secret, "{api_key}:{timestamp}:{sha256(body)}")
   * Pour les requêtes multipart (upload), le corps signé est vide.
   */
  _authHeaders(bodyBytes = Buffer.alloc(0)) {
    const ts = String(Math.floor(Date.now() / 1000));
    const bodyHash = createHash('sha256').update(bodyBytes).digest('hex');
    const signature = createHmac('sha256', this.hmacSecret)
      .update(`${this.apiKey}:${ts}:${bodyHash}`)
      .digest('hex');
    return { 'X-API-Key': this.apiKey, 'X-Timestamp': ts, 'X-Signature': signature };
  }

  async _request(method, path, { json, form, userId, timeout } = {}) {
    const headers = { ...this._authHeaders(json ? Buffer.from(JSON.stringify(json)) : undefined) };
    let body;
    if (json !== undefined) {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(json);
    } else if (form) {
      body = form;   // multipart → signature sur corps vide (cf. doc serveur)
    }
    if (userId) headers['X-User-Id'] = userId;

    const res = await fetch(this.baseUrl + path, {
      method, headers, body,
      signal: AbortSignal.timeout(timeout ?? this.timeout),
    });
    const text = await res.text();
    let data;
    try { data = JSON.parse(text); } catch { data = { raw: text }; }
    if (!res.ok) {
      const detail = data.detail || data.error || text;
      throw new Error(`StorageHub HTTP ${res.status} : ${detail}`);
    }
    return data;
  }

  /* ──────────────────────── API haut niveau ─────────────────────────── */

  async _filePart(filePath) {
    const buf = await readFile(filePath);
    return new File([buf], basename(filePath));
  }

  /**
   * Upload une photo produit publique (catégorie "avatars").
   * Retour : { file_id, url (publique permanente), thumbnail_url, checksum, size }
   */
  uploadProductImage(filePath, { tags = {}, ownerId = null, folder = null } = {}) {
    return this.upload(filePath, 'avatars', { tags, ownerId, folder });
  }

  /**
   * Upload générique — catégories :
   *   avatars  → publique (photos produits) : réponse.url = URL permanente
   *   files    → privée générique · kyc → privée réglementée · receipts → privée
   */
  async upload(filePath, category = 'avatars', { tags = {}, ownerId = null, folder = null } = {}) {
    const form = new FormData();
    form.append('category', category);
    if (ownerId) form.append('owner_user_id', ownerId);
    if (Object.keys(tags).length) form.append('tags', JSON.stringify(tags));
    if (folder) form.append('folder', folder);
    form.append('file', await this._filePart(filePath));
    return this._request('POST', '/v1/files', { form, userId: ownerId });
  }

  /**
   * Importe une image depuis une URL distante — idéal pour migrer
   * un ancien catalogue : StorageHub télécharge le fichier elle-même.
   */
  uploadFromUrl(imageUrl, { category = 'avatars', tags = {}, folder = null } = {}) {
    const json = { url: imageUrl, category };
    if (Object.keys(tags).length) json.tags = tags;
    if (folder) json.folder = folder;
    return this._request('POST', '/v1/files/from-url', { json });
  }

  /** Upload groupé — plusieurs photos d'un même article en un appel. */
  async uploadBulk(filePaths, { category = 'avatars', tags = {} } = {}) {
    const form = new FormData();
    form.append('category', category);
    if (Object.keys(tags).length) form.append('tags', JSON.stringify(tags));
    for (const p of filePaths) form.append('files', await this._filePart(p));
    return this._request('POST', '/v1/files/bulk', { form });
  }

  /**
   * URL signée temporaire pour un fichier PRIVÉ (facture, KYC…).
   * TTL plafonné par le plan — data.warning signale le plafonnement.
   */
  signedUrl(fileId, ttlSeconds = 300) {
    return this._request('GET', `/v1/files/${fileId}/signed?ttl=${ttlSeconds}`);
  }

  /** Crée un lien de partage public révocable (/share/{token}). */
  shareLink(fileId) {
    return this._request('POST', `/v1/files/${fileId}/share`, { json: {} });
  }

  /** Supprime définitivement un fichier (disque + base). */
  delete(fileId) {
    return this._request('DELETE', `/v1/files/${fileId}`);
  }

  /** Liste paginée des fichiers. */
  listFiles({ page = 1, limit = 50, category = null, q = null } = {}) {
    const p = new URLSearchParams({ page, limit });
    if (category) p.set('category', category);
    if (q) p.set('q', q);
    return this._request('GET', `/v1/files?${p}`);
  }
}
