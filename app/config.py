"""
StorageHub — Storage Service Configuration
"""
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Serveur
    app_env:  str = "development"
    app_host: str = "0.0.0.0"
    app_port: int = 8080
    base_url: str = "http://localhost:8080"

    # Base de données
    database_url: str = "sqlite+aiosqlite:///./sendbid_storage.db"

    # Auth
    api_key:                        str = "dev-api-key-sendbid-2024"
    hmac_secret:                    str = "dev-hmac-secret-sendbid-2024"
    hmac_timestamp_tolerance_seconds: int = 30

    # Compte administrateur plateforme — connexion via /ui/login.html avec
    # ces identifiants → accès complet /v1/admin/* + console /ui/admin.html.
    # Configurés uniquement par variables d'environnement (vide = désactivé).
    admin_email:    str = ""
    admin_password: str = ""

    # Documentation API publique (/docs Swagger + /openapi.json) — utile aux
    # intégrateurs ; désactivable par EXPOSE_API_DOCS=false.
    expose_api_docs: bool = True

    # Chiffrement au repos (KYC + reçus)
    encryption_key: str = "dev-encryption-key-sendbid-2024"
    # Anciennes clés (CSV) — déchiffrement uniquement, pour la rotation :
    # les nouveaux fichiers utilisent toujours ENCRYPTION_KEY.
    legacy_encryption_keys: str = ""

    # Stockage
    upload_root:          str = "./uploads"
    max_size_avatar_mb:   int = 5
    max_size_kyc_mb:      int = 10
    max_size_receipt_mb:  int = 10
    max_size_file_mb:     int = 100
    storage_backend:      str = "local"   # "local" | "s3"

    # S3 / Cloudflare R2 / MinIO (si storage_backend = "s3")
    s3_bucket:          str = "storagehub"
    s3_endpoint_url:    str = ""
    s3_access_key:      str = ""
    s3_secret_key:      str = ""
    s3_region:          str = "us-east-1"
    s3_public_base_url: str = ""

    # URLs signées
    signed_url_ttl: int = 60

    # CDN
    cdn_base_url: str = "http://localhost:8080"

    # Monitoring
    disk_alert_threshold_percent: int = 80

    # Sécurité optionnelle
    virustotal_api_key: str = ""   # Laissez vide pour désactiver

    # Rate limiting distribué (optionnel — sinon compteurs en mémoire)
    redis_url: str = ""            # ex: redis://localhost:6379/0

    # Proxy de confiance pour X-Forwarded-For (rate limiting par IP).
    # CSV d'IPs du/des reverse-proxy frontaux ("*" = tous — uniquement si
    # le service n'est JAMAIS exposé directement).
    trusted_proxy: str = ""

    # Rétention des journaux d'audit (jours)
    audit_retention_days: int = 365

    # Upload multipart (gros fichiers, reprise possible)
    multipart_part_size_mb:  int = 8       # taille par défaut d'une part
    multipart_max_parts:     int = 1000    # comme S3 : 1..1000 parts/session
    multipart_session_hours: int = 24      # TTL d'une session non complétée
    multipart_max_size_mb:   int = 2048    # plafond absolu du fichier assemblé

    # Billing Stripe (optionnel — inactif si non configuré)
    stripe_secret_key:     str = ""
    stripe_webhook_secret: str = ""
    stripe_price_starter:  str = ""
    stripe_price_pro:      str = ""
    stripe_price_business: str = ""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")

    @property
    def upload_path(self) -> Path:
        return Path(self.upload_root)

    @property
    def max_sizes_bytes(self) -> dict:
        return {
            "avatars":  self.max_size_avatar_mb  * 1024 * 1024,
            "kyc":      self.max_size_kyc_mb     * 1024 * 1024,
            "receipts": self.max_size_receipt_mb * 1024 * 1024,
            "files":    self.max_size_file_mb    * 1024 * 1024,
        }

    @property
    def allowed_mimes(self) -> dict:
        return {
            "avatars":  ["image/jpeg", "image/png", "image/webp"],
            "kyc":      ["image/jpeg", "image/png", "application/pdf"],
            "receipts": ["image/jpeg", "image/png", "application/pdf"],
            "files":    ["*"],   # catégorie générique — tout type sauf exécutables (bloqués par l'antivirus)
        }

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def legacy_keys(self) -> list:
        return [k.strip() for k in self.legacy_encryption_keys.split(",") if k.strip()]


# ── Plans d'abonnement ─────────────────────────────────────────────────────────
# Chaque plan définit un niveau de service qui s'applique à une application externe.
# Les limites sont appliquées côté serveur à chaque upload.
PLANS = {
    "free": {
        "name":               "Gratuit",
        "price_monthly":      0,
        "storage_mb":         500,           # 500 MB
        "max_keys":           1,
        "signed_url_max_ttl": 60,            # 1 minute
        "support":            "Community",
        "upload_rate_per_min": 20,
        "max_file_size_mb":   5,
        "webhooks":           False,
        "encryption":         True,          # chiffrement toujours actif — sécurité, pas une option payante
        "bulk_upload":        False,
        "badge":              "Starter",
        "color":              "#6b7280",
    },
    "starter": {
        "name":               "Starter",
        "price_monthly":      5,
        "storage_mb":         2 * 1024,      # 2 GB
        "max_keys":           2,
        "signed_url_max_ttl": 120,           # 2 minutes
        "support":            "Email",
        "upload_rate_per_min": 40,
        "max_file_size_mb":   10,
        "webhooks":           True,
        "encryption":         True,
        "bulk_upload":        False,
        "badge":              "Populaire",
        "color":              "#3b82f6",
    },
    "pro": {
        "name":               "Pro",
        "price_monthly":      19,
        "storage_mb":         50 * 1024,     # 50 GB
        "max_keys":           5,
        "signed_url_max_ttl": 300,           # 5 minutes
        "support":            "Email 24h",
        "upload_rate_per_min": 60,
        "max_file_size_mb":   25,
        "webhooks":           True,
        "encryption":         True,
        "bulk_upload":        True,
        "badge":              "Pro",
        "color":              "#8b5cf6",
    },
    "business": {
        "name":               "Business",
        "price_monthly":      79,
        "storage_mb":         500 * 1024,    # 500 GB
        "max_keys":           20,
        "signed_url_max_ttl": 3600,          # 1 heure
        "support":            "Prioritaire + SLA 99.9%",
        "upload_rate_per_min": 300,
        "max_file_size_mb":   100,
        "webhooks":           True,
        "encryption":         True,
        "bulk_upload":        True,
        "badge":              "Entreprise",
        "color":              "#f59e0b",
    },
    # Plan sans limites — la sentinelle -1 désactive le contrôle correspondant
    # (quota, taille fichier, clés, TTL, rate limit). Réservé à l'attribution
    # admin après accord commercial.
    "unlimited": {
        "name":               "Illimité",
        "price_monthly":      199,
        "storage_mb":         -1,            # illimité
        "max_keys":           -1,            # illimité
        "signed_url_max_ttl": -1,            # plafond API seul : 24 h
        "support":            "Dédié + SLA 99.99%",
        "upload_rate_per_min": -1,           # illimité
        "max_file_size_mb":   -1,            # illimité
        "webhooks":           True,
        "encryption":         True,
        "bulk_upload":        True,
        "badge":              "Illimité",
        "color":              "#10b981",
        "unlimited":          True,
    },
}


def get_plan(plan_id: str) -> dict:
    return PLANS.get(plan_id, PLANS["free"])


settings = Settings()

# Garde-fou : jamais de secrets de dev en production.
if settings.is_production:
    _insecure = [
        name for name, val in (
            ("API_KEY", settings.api_key),
            ("HMAC_SECRET", settings.hmac_secret),
            ("ENCRYPTION_KEY", settings.encryption_key),
        ) if not val or val.startswith("dev-")
    ]
    if _insecure:
        raise RuntimeError(
            "Secrets de dev détectés en production : " + ", ".join(_insecure)
            + " — définissez-les via les variables d'environnement."
        )
