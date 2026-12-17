# StorageHub — Architecture

Vue d'ensemble technique du service : composants, flux, modèle multi-tenant,
déploiement et observabilité.

---

## 1. Vue globale

```
                    ┌────────────────────────────────────────────┐
 Navigateurs ──────►│ Traefik (HTTPS, Let's Encrypt)             │
 Intégrateurs ─────►│ storagehub.aiforge.world                   │
                    └───────────────┬────────────────────────────┘
                                    │
                    ┌───────────────▼────────────────────────────┐
                    │ FastAPI (app/) — Uvicorn, stateless        │
                    │  • routers : files, accounts, webhooks,    │
                    │    billing, admin, public, health          │
                    │  • auth.py — clés API + HMAC + JWT         │
                    │  • ratelimit.py — mémoire ou Redis         │
                    │  • tasks/purge.py — APScheduler            │
                    │  • ui/ — pages statiques (routes propres)  │
                    └───┬────────────┬────────────┬──────────────┘
                        │            │            │
              ┌─────────▼──┐  ┌──────▼─────┐  ┌───▼──────────────┐
              │ PostgreSQL │  │  Stockage  │  │ Services externes │
              │  (tables   │  │  backends  │  │ Stripe · SMTP     │
              │  métier +  │  │ local | S3 │  │ Redis (optionnel) │
              │  audit)    │  │            │  │                    │
              └────────────┘  └────────────┘  └───────────────────┘
```

**Un seul conteneur applicatif** (Docker, Dokploy) + un conteneur Postgres.
L'app est **stateless** : tout l'état est en base ou sur le backend de stockage —
les instances peuvent être multipliées derrière Traefik sans session sticky.

---

## 2. Modèle multi-tenant

Cœur de la conception : **une seule instance sert N clients isolés**.

```
Client (tenant)
 ├── ApiKey[]        — hachées SHA-256 au repos, révocables
 ├── StoredFile[]    — fichiers, scopés client_id (+ owner_user_id)
 ├── Webhook[]       — + WebhookDelivery[] (historique)
 ├── ShareLink[]     — liens de partage
 ├── MultipartUpload[]/Part[]
 └── AuditLog[]      — accès sensibles, filtrable par tenant
```

- **Isolation** : `client_id` est filtré en base sur **chaque** requête ;
  une clé d'un tenant ne peut jamais atteindre les données d'un autre
  (404, pas 403 — pas de fuite d'existence). Testé par `test_access_control.py`.
- **Rôles** : clé client → son tenant · clé maître (`API_KEY` env) → `is_admin`,
  accès `/v1/admin/*` transverse · `X-User-Id`/`X-User-Role` → sous-utilisateur
  final *à l'intérieur* du tenant (les rôles admin sont ignorés sur clé client —
  anti-élévation).
- **Plan** (`free|starter|pro|business|unlimited`) : quotas storage, taille
  fichier, clés, TTL signé, webhooks, bulk, rate limit — appliqués côté serveur.

## 3. Authentification — 3 modes

| Mode | Qui | Headers |
|------|-----|---------|
| **Clé API + HMAC** | intégrateurs S2S (prod) | `X-API-Key` `X-Timestamp` `X-Signature` — signature SHA-256 du message, anti-rejeu 30 s |
| **Clé API souple** | dev uniquement (`APP_ENV!=production`) | `X-API-Key` (+ `X-User-Id`) |
| **JWT** | dashboard/client UI | `Authorization: Bearer …` (login email+MDP → token) |

## 4. Pipeline fichier (upload → serve)

```
upload ──► validation MIME (magic bytes) ──► antivirus (EICAR/exe/PDF-JS)
       ──► purge EXIF ──► quota check ──► backend.write()
       ──► chiffrement AES-256-GCM par tenant (kyc/receipts)
       ──► ligne StoredFile + AuditLog ──► dispatch webhook file.uploaded
```

- **Serving** : `GET /v1/files/{id}` (auth, stream chunké, abort précoce) ·
  `/v1/public/avatars/{id}` (public, cache) · `/v1/files/{id}/signed` (TTL
  plafonné par plan, secret dédié dérivé) · `/v1/files/{id}/thumbnail`.
- **Gros fichiers** : multipart `init` → `PUT parts` (8 Mo) → `complete`,
  sessions persistées 24 h, re-jouables.
- **Anti-SSRF** : `/from-url` + URLs de webhooks — IPs privées/metadata cloud
  bloquées, redirections re-validées, épinglage d'IP anti DNS-rebinding.

## 5. Routage HTTP

Préfixe d'API : `/v1/*`. UI statique servie par routes propres
(`/login`, `/register`, `/dashboard`, `/admin`, `/documentation`,
`/integration`, `/test`) — le catch-all `GET /{page_name}` mappe vers
`ui/<page>.html` ; `/ui/*.html` reste actif (rétro-compat). `/docs` =
Swagger FastAPI, `/documentation` = doc intégrateur HTML.

## 6. Base de données

PostgreSQL 16 (SQLite possible en dev). Tables : `clients`, `api_keys`,
`stored_files`, `audit_logs`, `webhooks`, `webhook_deliveries`, `share_links`,
`multipart_uploads`, `multipart_parts`. Migrations : Alembic
(`alembic upgrade head`) + filets idempotents au démarrage
(`database.py`). Suppression client = **cascade explicite** sur les 9 tables
+ fichiers disque.

## 7. Déploiement (VPS OVH — Dokploy)

| Élément | Détail |
|---|---|
| Orchestration | Dokploy — compose `storagehub` (app + postgres), composeId `72yvd0tQNiRpWPqv7VOOo` |
| Reverse proxy | Traefik — TLS auto, `storagehub.aiforge.world` |
| CI | push branche `franck` → trigger deploy via API Dokploy |
| Secrets | variables d'env Dokploy (`.env` hors repo) |

### Stack monitoring (`vps-monitoring`, projet `monitoring`)

```
Prometheus ──scrape──► blackbox (HTTPS probes ×6 services) + node-exporter
     │ alertes (ServiceDown 3m, ServiceDegraded 5m, DiskAlmostFull >80%,
     │          DiskCritical >90%, MonitoringTargetDown)
     ▼
Alertmanager ──SMTP IONOS──► franck.tchouta@worldwide-international.business
```

Ports 9090/9093 bindés **loopback uniquement** — accès via tunnel SSH
(`ssh -L 9090:localhost:9090 root@57.129.179.22`).

## 8. Intégrations livrées

- `sdk/` — clients Python & JavaScript génériques
- `integrations/ecommerce/` — clients PHP/Node orientés e-commerce
  (`uploadProductImage` → URL publique, import depuis URL, bulk)
- `GET /v1/integration/guide` — guide machine-readable

## 9. Tests & qualité

`pytest` — **78 tests** : uploads, sécurité (SSRF, MIME, EICAR, traversal),
isolation multi-tenant, plans/quotas, rate limiting, pagination, durcissement.
