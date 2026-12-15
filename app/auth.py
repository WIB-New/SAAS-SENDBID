"""
StorageHub — Authentication middleware
- Per-client API key + HMAC-SHA256 verification (service-to-service)
- Master API key from env (internal/admin use)
- JWT session auth for the client dashboard
- User identity extraction (X-User-Id / X-User-Role)
"""
import hashlib
import hmac
import time
from datetime import datetime
from app.utils.time import utcnow
from typing import Optional

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app import models
from app.utils.security import decode_session_token, hash_api_key


class AuthContext:
    """Extracted auth info from a request."""

    def __init__(
        self,
        user_id: str,
        role: str = "user",
        is_service: bool = False,
        client_id: Optional[str] = None,
        plan: str = "internal",
    ):
        self.user_id = user_id
        self.role = role
        self.is_service = is_service
        self.client_id = client_id  # tenant (None for master key)
        self.plan = plan

    @property
    def is_master(self) -> bool:
        """Clé maître interne (depuis l'env) — pas une clé client."""
        return self.plan == "internal"

    @property
    def is_admin(self) -> bool:
        """
        Privilège global : réservé à la clé maître interne.
        X-User-Role est auto-déclaré par l'appelant — une clé client ne doit
        pas pouvoir s'élever en administrateur global via un simple header.
        """
        return self.is_master and self.role in ("admin", "kyc_agent")

    @property
    def is_tenant_admin(self) -> bool:
        """
        Admin déclaré au sein d'un tenant : peut voir les fichiers de son
        propre client_id, sans jamais franchir la frontière du tenant.
        """
        return self.client_id is not None and self.role in ("admin", "kyc_agent")

    def can_access_file(self, file_owner_id: str, file_client_id: Optional[str] = None) -> bool:
        """Check if this caller may access a file."""
        if self.is_admin:
            return True
        if self.client_id or file_client_id:
            # Tenant isolation first: a client key may only touch files of its
            # own tenant — X-User-Id is client-controlled and must not grant
            # cross-tenant access.
            return bool(
                self.client_id and file_client_id
                and self.client_id == file_client_id
            )
        # Master-key files (client_id=None): owner match only
        return self.user_id == file_owner_id


def _verify_hmac_signature(
    api_key: str,
    timestamp: str,
    signature: str,
    body: bytes,
    secret: str,
) -> bool:
    """
    Verify service-to-service HMAC-SHA256 signature.
    Message = api_key + ":" + timestamp + ":" + sha256(body)
    """
    try:
        ts = int(timestamp)
    except (ValueError, TypeError):
        return False

    # Timestamp tolerance check
    tolerance = settings.hmac_timestamp_tolerance_seconds
    if abs(time.time() - ts) > tolerance:
        return False

    body_hash = hashlib.sha256(body).hexdigest()
    message = f"{api_key}:{timestamp}:{body_hash}"
    expected = hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()

    return hmac.compare_digest(expected, signature)


async def _resolve_api_key(
    db: AsyncSession, api_key: str
) -> tuple[Optional[str], Optional[str], str]:
    """
    Resolve an API key to (hmac_secret, client_id, plan).
    Returns (None, None, "") if unknown.
    """
    # Master key from env — internal/admin use, no quota
    if hmac.compare_digest(api_key, settings.api_key):
        return settings.hmac_secret, None, "internal"

    # Client key in DB — la colonne stocke l'empreinte SHA-256, pas la clé.
    result = await db.execute(
        select(models.ApiKey).where(
            models.ApiKey.api_key == hash_api_key(api_key),
            models.ApiKey.revoked == False,
        )
    )
    key_row = result.scalar_one_or_none()
    if not key_row:
        return None, None, ""

    # Key's client must be active
    result = await db.execute(
        select(models.Client).where(models.Client.id == key_row.client_id)
    )
    client = result.scalar_one_or_none()
    if not client or not client.is_active:
        return None, None, ""

    # last_used_at : écriture throttlée (1×/60 s par clé) — sinon chaque
    # requête authentifiée coûte un UPDATE en base.
    now = utcnow()
    if key_row.last_used_at is None or (now - key_row.last_used_at).total_seconds() > 60:
        key_row.last_used_at = now
        await db.commit()
    return key_row.hmac_secret, key_row.client_id, client.plan


async def get_auth_context(
    request: Request,
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    x_timestamp: Optional[str] = Header(None, alias="X-Timestamp"),
    x_signature: Optional[str] = Header(None, alias="X-Signature"),
    x_user_id: Optional[str] = Header(None, alias="X-User-Id"),
    x_user_role: Optional[str] = Header(None, alias="X-User-Role"),
    authorization: Optional[str] = Header(None, alias="Authorization"),
    db: AsyncSession = Depends(get_db),
) -> AuthContext:
    """
    FastAPI dependency that validates auth and returns an AuthContext.

    Three modes:
    1. Full service-to-service: X-API-Key + X-Timestamp + X-Signature
       The backend passes the end-user identity via X-User-Id / X-User-Role.
       Le rôle "admin"/"kyc_agent" n'est honoré au niveau global que pour la
       clé maître interne ; pour une clé client, il est confiné au tenant.
    2. Simple API key (dev/test only): X-API-Key alone.
    3. Dashboard session: Authorization Bearer JWT — le titulaire du compte
       est tenant-admin de son propre client_id.
    """
    if not x_api_key:
        # Mode dashboard : session JWT du titulaire du compte.
        if authorization and authorization.startswith("Bearer "):
            client_id = decode_session_token(authorization[7:])
            if client_id:
                result = await db.execute(
                    select(models.Client).where(models.Client.id == client_id)
                )
                client = result.scalar_one_or_none()
                if client and client.is_active:
                    return AuthContext(
                        user_id=client.email, role="admin",
                        is_service=False, client_id=client.id, plan=client.plan,
                    )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header",
        )

    hmac_secret, client_id, plan = await _resolve_api_key(db, x_api_key)
    if hmac_secret is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid API key",
        )

    # HMAC verification (production mode)
    if x_timestamp and x_signature:
        try:
            body = await request.body()
        except RuntimeError:
            # Multipart uploads: FastAPI consumes the stream while parsing
            # form fields before this dependency runs. The client signs
            # sha256(b"") for uploads, so treat the body as empty.
            body = b""
        if not _verify_hmac_signature(
            x_api_key, x_timestamp, x_signature, body, hmac_secret
        ):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Invalid or expired HMAC signature",
            )
        is_service = True
    else:
        # Dev mode: simple API key only
        if settings.is_production:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="HMAC signature required in production",
            )
        is_service = False

    # Borner la longueur — les colonnes DB sont String(255)/String(50),
    # un header plus long provoquerait une erreur 500 à l'INSERT.
    user_id = (x_user_id or "anonymous")[:255]
    role = (x_user_role or "user")[:50]

    return AuthContext(
        user_id=user_id, role=role, is_service=is_service,
        client_id=client_id, plan=plan,
    )


async def get_current_client(
    request: Request,
    authorization: Optional[str] = Header(None, alias="Authorization"),
    db: AsyncSession = Depends(get_db),
) -> models.Client:
    """Dashboard session auth — Bearer JWT → Client."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header",
        )
    client_id = decode_session_token(authorization[7:])
    if not client_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid",
        )
    result = await db.execute(
        select(models.Client).where(models.Client.id == client_id)
    )
    client = result.scalar_one_or_none()
    if not client or not client.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account not found or disabled",
        )
    return client


async def get_client_from_api_key(
    request: Request,
    x_api_key: Optional[str] = Header(None, alias="X-API-Key"),
    x_timestamp: Optional[str] = Header(None, alias="X-Timestamp"),
    x_signature: Optional[str] = Header(None, alias="X-Signature"),
    authorization: Optional[str] = Header(None, alias="Authorization"),
    db: AsyncSession = Depends(get_db),
) -> models.Client:
    """
    Résolution flexible du client :
    - Depuis le JWT Bearer (Authorization) — pour le dashboard
    - Depuis l'API key (X-API-Key) — pour les intégrateurs externes ;
      en production la signature HMAC est exigée comme partout ailleurs.
    """
    # Essai 1 : JWT Bearer
    if authorization and authorization.startswith("Bearer "):
        client_id = decode_session_token(authorization[7:])
        if client_id:
            r = await db.execute(select(models.Client).where(models.Client.id == client_id))
            c = r.scalar_one_or_none()
            if c and c.is_active:
                return c

    # Essai 2 : API key directe
    if x_api_key:
        # Clé master → pas de client associé, erreur explicite
        if hmac.compare_digest(x_api_key, settings.api_key):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="MASTER_KEY_NO_CLIENT",
            )
        hmac_secret, client_id, _ = await _resolve_api_key(db, x_api_key)
        if not client_id:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="INVALID_CLIENT_KEY",
            )
        # En production, la clé seule ne suffit pas — vérifier la signature
        # HMAC (corps vide pour les requêtes GET de stats/usage).
        if settings.is_production:
            if not (x_timestamp and x_signature):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="HMAC signature required in production",
                )
            body = await request.body()
            if not _verify_hmac_signature(
                x_api_key, x_timestamp, x_signature, body, hmac_secret
            ):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Invalid or expired HMAC signature",
                )
        r = await db.execute(select(models.Client).where(models.Client.id == client_id))
        c = r.scalar_one_or_none()
        if c and c.is_active:
            return c
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="INVALID_CLIENT_KEY",
        )

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="MISSING_API_KEY",
    )
