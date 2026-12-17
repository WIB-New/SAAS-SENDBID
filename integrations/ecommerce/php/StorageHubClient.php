<?php
/**
 * StorageHubClient — client PHP pour l'API StorageHub.
 *
 * Usage typique e-commerce : votre serveur héberge le site, StorageHub
 * héberge et sert les photos produits (catégorie "avatars" → URL publique
 * permanente, utilisable directement dans <img src="...">).
 *
 *   $sh = new StorageHubClient(
 *       'https://storagehub.aiforge.world',
 *       getenv('STORAGEHUB_API_KEY'),
 *       getenv('STORAGEHUB_HMAC_SECRET'),
 *   );
 *   $res = $sh->uploadProductImage('/tmp/photo.jpg', ['sku' => 'REF-123']);
 *   echo $res['url'];   // https://storagehub.../v1/public/avatars/<id>
 *
 * ⚠️ À exécuter UNIQUEMENT côté serveur — ne jamais exposer la clé/HMAC
 *    dans le code livré au navigateur.
 */
class StorageHubClient
{
    private string $baseUrl;
    private string $apiKey;
    private string $hmacSecret;
    private int $timeout;

    public function __construct(
        string $baseUrl,
        string $apiKey,
        string $hmacSecret,
        int $timeout = 60
    ) {
        $this->baseUrl    = rtrim($baseUrl, '/');
        $this->apiKey     = $apiKey;
        $this->hmacSecret = $hmacSecret;
        $this->timeout    = $timeout;
    }

    /* ──────────────────────────── Bas niveau ──────────────────────────── */

    /**
     * En-têtes d'authentification : X-API-Key + X-Timestamp + X-Signature.
     * Signature = HMAC_SHA256(secret, "{api_key}:{timestamp}:{sha256(body)}")
     * Pour les requêtes multipart (upload), le corps signé est vide.
     */
    private function authHeaders(string $body = ''): array
    {
        $ts        = (string) time();
        $bodyHash  = hash('sha256', $body);
        $signature = hash_hmac(
            'sha256',
            "{$this->apiKey}:{$ts}:{$bodyHash}",
            $this->hmacSecret
        );
        return [
            'X-API-Key: '   . $this->apiKey,
            'X-Timestamp: ' . $ts,
            'X-Signature: ' . $signature,
        ];
    }

    private function request(
        string $method,
        string $path,
        array $options = []
    ): array {
        $ch = curl_init($this->baseUrl . $path);
        $headers = $options['headers'] ?? [];

        // Signature : corps JSON si fourni, sinon corps vide (multipart, GET…)
        $signBody = $options['json'] !== null
            ? json_encode($options['json'], JSON_UNESCAPED_SLASHES)
            : '';
        $headers = array_merge($this->authHeaders($signBody), $headers);

        if ($options['json'] !== null) {
            $headers[] = 'Content-Type: application/json';
            curl_setopt($ch, CURLOPT_POSTFIELDS, $signBody);
        } elseif ($options['multipart'] !== null) {
            $headers[] = 'Expect:';   // évite le handshake 100-continue
            curl_setopt($ch, CURLOPT_POSTFIELDS, $options['multipart']);
        }

        curl_setopt_array($ch, [
            CURLOPT_CUSTOMREQUEST   => $method,
            CURLOPT_HTTPHEADER      => $headers,
            CURLOPT_RETURNTRANSFER  => true,
            CURLOPT_TIMEOUT         => $options['timeout'] ?? $this->timeout,
            CURLOPT_FOLLOWLOCATION  => false,
        ]);
        if ($options['user_id'] !== null) {
            $headers2 = ['X-User-Id: ' . $options['user_id']];
            curl_setopt($ch, CURLOPT_HTTPHEADER, array_merge($headers, $headers2));
        }

        $raw  = curl_exec($ch);
        $code = curl_getinfo($ch, CURLINFO_HTTP_CODE);
        $err  = curl_error($ch);
        curl_close($ch);

        if ($raw === false) {
            throw new RuntimeException("StorageHub réseau : {$err}");
        }
        $data = json_decode($raw, true);
        if ($code >= 400) {
            $detail = is_array($data) ? ($data['detail'] ?? $data['error'] ?? $raw) : $raw;
            throw new RuntimeException("StorageHub HTTP {$code} : {$detail}");
        }
        return is_array($data) ? $data : ['raw' => $raw];
    }

    /* ──────────────────────── API haut niveau ─────────────────────────── */

    /**
     * Upload une photo produit publique (catégorie "avatars").
     * Retour : ['file_id'=>…, 'url'=>URL publique permanente,
     *           'thumbnail_url'=>…, 'checksum'=>sha256, 'size'=>octets]
     *
     * @param string $filePath  Chemin local de l'image (jpg/png/webp…)
     * @param array  $tags      Métadonnées libres (ex: ['sku'=>'REF-123'])
     * @param string|null $ownerId  Identifiant de l'article/utilisateur
     */
    public function uploadProductImage(
        string $filePath,
        array $tags = [],
        ?string $ownerId = null,
        ?string $folder = null
    ): array {
        return $this->upload($filePath, 'avatars', $tags, $ownerId, $folder);
    }

    /**
     * Upload générique — choisissez la catégorie :
     *   avatars  → publique (photos produits) : réponse.url = URL permanente
     *   files    → privée générique
     *   kyc      → privée réglementée (documents d'identité)
     *   receipts → privée (reçus, factures)
     */
    public function upload(
        string $filePath,
        string $category = 'avatars',
        array $tags = [],
        ?string $ownerId = null,
        ?string $folder = null
    ): array {
        if (!is_file($filePath)) {
            throw new InvalidArgumentException("Fichier introuvable : {$filePath}");
        }
        $fields = [
            'category' => $category,
            'file'     => new CURLFile($filePath),
        ];
        if ($tags)    { $fields['tags']          = json_encode($tags); }
        if ($ownerId) { $fields['owner_user_id'] = $ownerId; }
        if ($folder)  { $fields['folder']        = $folder; }

        return $this->request('POST', '/v1/files', [
            'multipart' => $fields,
            'user_id'   => $ownerId,
        ]);
    }

    /**
     * Importe une image depuis une URL distante (ex : migration d'un
     * ancien catalogue — StorageHub télécharge le fichier lui-même).
     */
    public function uploadFromUrl(
        string $imageUrl,
        string $category = 'avatars',
        array $tags = [],
        ?string $folder = null
    ): array {
        $body = ['url' => $imageUrl, 'category' => $category];
        if ($tags)   { $body['tags']   = $tags; }
        if ($folder) { $body['folder'] = $folder; }
        return $this->request('POST', '/v1/files/from-url', ['json' => $body]);
    }

    /** Upload groupé — plusieurs photos d'un même article en un appel. */
    public function uploadBulk(
        array $filePaths,
        string $category = 'avatars',
        array $tags = []
    ): array {
        $fields = ['category' => $category];
        if ($tags) { $fields['tags'] = json_encode($tags); }
        foreach ($filePaths as $i => $p) {
            if (!is_file($p)) {
                throw new InvalidArgumentException("Fichier introuvable : {$p}");
            }
            $fields["files[{$i}]"] = new CURLFile($p);
        }
        return $this->request('POST', '/v1/files/bulk', ['multipart' => $fields]);
    }

    /**
     * URL signée temporaire pour un fichier PRIVÉ (facture, KYC…).
     * TTL plafonné par le plan — un champ 'warning' signale le plafonnement.
     */
    public function signedUrl(string $fileId, int $ttlSeconds = 300): array
    {
        return $this->request('GET',
            "/v1/files/{$fileId}/signed?ttl={$ttlSeconds}");
    }

    /** Crée un lien de partage public révocable (/share/{token}). */
    public function shareLink(string $fileId): array
    {
        return $this->request('POST', "/v1/files/{$fileId}/share",
            ['json' => new stdClass()]);
    }

    /** Supprime définitivement un fichier (disque + base). */
    public function delete(string $fileId): array
    {
        return $this->request('DELETE', "/v1/files/{$fileId}");
    }

    /** Liste paginée des fichiers. */
    public function listFiles(
        int $page = 1, int $limit = 50,
        ?string $category = null, ?string $q = null
    ): array {
        $qs = "page={$page}&limit={$limit}";
        if ($category) { $qs .= '&category=' . urlencode($category); }
        if ($q)        { $qs .= '&q=' . urlencode($q); }
        return $this->request('GET', "/v1/files?{$qs}");
    }
}
