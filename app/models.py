"""
StorageHub — SQLAlchemy ORM models
"""
import uuid
from datetime import datetime
from sqlalchemy import String, Integer, DateTime, Text, Boolean, ForeignKey, JSON, Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import func
import enum

from app.database import Base


def gen_uuid() -> str:
    return str(uuid.uuid4())


class FileCategory(str, enum.Enum):
    avatars  = "avatars"
    kyc      = "kyc"
    receipts = "receipts"
    files    = "files"


# ── Client SaaS ────────────────────────────────────────────────────────────────
class Client(Base):
    """Compte client SaaS — chaque client possède ses propres credentials API."""
    __tablename__ = "clients"

    id:           Mapped[str]       = mapped_column(String(36),  primary_key=True, default=gen_uuid)
    email:        Mapped[str]       = mapped_column(String(255), nullable=False, unique=True, index=True)
    password_hash: Mapped[str]      = mapped_column(String(255), nullable=False)
    company_name: Mapped[str|None]  = mapped_column(String(255), nullable=True)
    plan:         Mapped[str]       = mapped_column(String(30),  nullable=False, default="free")
    is_active:    Mapped[bool]      = mapped_column(Boolean,     default=True, nullable=False)
    created_at:   Mapped[datetime]  = mapped_column(DateTime,    server_default=func.now(), nullable=False)

    api_keys: Mapped[list["ApiKey"]] = relationship("ApiKey", back_populates="client", lazy="select")
    webhooks: Mapped[list["Webhook"]] = relationship("Webhook", back_populates="client", lazy="select")

    def __repr__(self) -> str:
        return f"<Client {self.email} plan={self.plan}>"


class ApiKey(Base):
    """Credential API d'un client."""
    __tablename__ = "api_keys"

    id:          Mapped[str]          = mapped_column(String(36),  primary_key=True, default=gen_uuid)
    client_id:   Mapped[str]          = mapped_column(String(36),  ForeignKey("clients.id"), nullable=False, index=True)
    name:        Mapped[str]          = mapped_column(String(120), nullable=False, default="Default key")
    api_key:     Mapped[str]          = mapped_column(String(80),  nullable=False, unique=True, index=True)
    hmac_secret: Mapped[str]          = mapped_column(String(128), nullable=False)
    key_hint:    Mapped[str|None]     = mapped_column(String(64),  nullable=True)  # forme masquée affichable
    plan:        Mapped[str]          = mapped_column(String(30),  nullable=False, default="free")
    revoked:     Mapped[bool]         = mapped_column(Boolean,     default=False, nullable=False)
    created_at:  Mapped[datetime]     = mapped_column(DateTime,    server_default=func.now(), nullable=False)
    last_used_at: Mapped[datetime|None] = mapped_column(DateTime, nullable=True)

    client: Mapped["Client"] = relationship("Client", back_populates="api_keys")

    def __repr__(self) -> str:
        return f"<ApiKey {self.api_key[:12]}… client={self.client_id}>"


# ── Fichiers stockés ────────────────────────────────────────────────────────────
class StoredFile(Base):
    __tablename__ = "stored_files"

    id:                Mapped[str]       = mapped_column(String(36),   primary_key=True, default=gen_uuid)
    client_id:         Mapped[str|None]  = mapped_column(String(36),   ForeignKey("clients.id"), nullable=True, index=True)
    owner_user_id:     Mapped[str]       = mapped_column(String(255),  nullable=False, index=True)
    category:          Mapped[str]       = mapped_column(String(50),   nullable=False, index=True)
    original_filename: Mapped[str|None]  = mapped_column(String(512),  nullable=True)
    folder:            Mapped[str|None]  = mapped_column(String(512),  nullable=True, index=True)
    stored_path:       Mapped[str]       = mapped_column(String(1024), nullable=False)
    mime_type:         Mapped[str]       = mapped_column(String(128),  nullable=False)
    size_bytes:        Mapped[int]       = mapped_column(Integer,      nullable=False)
    checksum_sha256:   Mapped[str]       = mapped_column(String(64),   nullable=False)
    is_deleted:        Mapped[bool]      = mapped_column(Boolean,      default=False, nullable=False)
    created_at:        Mapped[datetime]  = mapped_column(DateTime,     server_default=func.now(), nullable=False)
    deleted_at:        Mapped[datetime|None] = mapped_column(DateTime, nullable=True)

    # Nouveaux champs v2
    tags:           Mapped[dict|None]   = mapped_column(JSON,        nullable=True, default=None)
    thumbnail_path: Mapped[str|None]    = mapped_column(String(1024),nullable=True)
    is_encrypted:   Mapped[bool]        = mapped_column(Boolean,     default=False, nullable=False)
    parent_id:      Mapped[str|None]    = mapped_column(String(36),  ForeignKey("stored_files.id"), nullable=True)
    version:        Mapped[int]         = mapped_column(Integer,     default=1, nullable=False)

    # Relations
    audit_logs: Mapped[list["AuditLog"]] = relationship("AuditLog", back_populates="file", lazy="select")
    # Auto-référence : parent (many→one) / versions (one→many).
    # remote_side explicite lève l'ambiguïté de direction sur la self-FK.
    parent:   Mapped["StoredFile|None"]   = relationship(
        "StoredFile", remote_side=[id], back_populates="versions",
        foreign_keys=[parent_id], lazy="select",
    )
    versions: Mapped[list["StoredFile"]] = relationship(
        "StoredFile", back_populates="parent",
        foreign_keys=[parent_id], lazy="select",
    )

    def is_public(self) -> bool:
        return self.category == FileCategory.avatars.value

    def __repr__(self) -> str:
        return f"<StoredFile id={self.id} cat={self.category} v{self.version}>"


# ── Audit ───────────────────────────────────────────────────────────────────────
class AuditLog(Base):
    """Journal d'accès aux fichiers sensibles."""
    __tablename__ = "audit_logs"

    id:                 Mapped[int]       = mapped_column(Integer,    primary_key=True, autoincrement=True)
    file_id:            Mapped[str]       = mapped_column(String(36), ForeignKey("stored_files.id"), nullable=False, index=True)
    requester_user_id:  Mapped[str]       = mapped_column(String(255),nullable=False)
    requester_role:     Mapped[str]       = mapped_column(String(50), nullable=False, default="user")
    action:             Mapped[str]       = mapped_column(String(50), nullable=False)
    ip_address:         Mapped[str|None]  = mapped_column(String(64), nullable=True)
    user_agent:         Mapped[str|None]  = mapped_column(String(512),nullable=True)
    timestamp:          Mapped[datetime]  = mapped_column(DateTime,   server_default=func.now(), nullable=False)
    success:            Mapped[bool]      = mapped_column(Boolean,    default=True, nullable=False)
    details:            Mapped[str|None]  = mapped_column(Text,       nullable=True)

    file: Mapped["StoredFile"] = relationship("StoredFile", back_populates="audit_logs")

    def __repr__(self) -> str:
        return f"<AuditLog file={self.file_id} action={self.action} by={self.requester_user_id}>"


# ── Liens de partage ────────────────────────────────────────────────────────────
class ShareLink(Base):
    """Lien public révocable vers un fichier — /share/{token}."""
    __tablename__ = "share_links"

    id:            Mapped[str]            = mapped_column(String(36),   primary_key=True, default=gen_uuid)
    token:         Mapped[str]            = mapped_column(String(64),   nullable=False, unique=True, index=True)
    file_id:       Mapped[str]            = mapped_column(String(36),   ForeignKey("stored_files.id"), nullable=False, index=True)
    client_id:     Mapped[str|None]       = mapped_column(String(36),   ForeignKey("clients.id"), nullable=True, index=True)
    owner_user_id: Mapped[str]            = mapped_column(String(255),  nullable=False)
    expires_at:    Mapped[datetime|None]  = mapped_column(DateTime,     nullable=True)
    is_active:     Mapped[bool]           = mapped_column(Boolean,      default=True, nullable=False)
    downloads:     Mapped[int]            = mapped_column(Integer,      default=0, nullable=False)
    created_at:    Mapped[datetime]       = mapped_column(DateTime,     server_default=func.now(), nullable=False)

    file: Mapped["StoredFile"] = relationship("StoredFile", lazy="select")

    def __repr__(self) -> str:
        return f"<ShareLink {self.token[:14]}… file={self.file_id}>"


# ── Webhooks ────────────────────────────────────────────────────────────────────
class Webhook(Base):
    """Endpoint de notification HTTP pour les événements fichiers."""
    __tablename__ = "webhooks"

    id:         Mapped[str]      = mapped_column(String(36),   primary_key=True, default=gen_uuid)
    client_id:  Mapped[str]      = mapped_column(String(36),   ForeignKey("clients.id"), nullable=False, index=True)
    url:        Mapped[str]      = mapped_column(String(2048), nullable=False)
    secret:     Mapped[str|None] = mapped_column(String(128),  nullable=True)   # Pour signer les payloads
    events:     Mapped[str]      = mapped_column(Text,         nullable=False, default="*")  # "*" ou "file.uploaded,file.deleted"
    is_active:  Mapped[bool]     = mapped_column(Boolean,      default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime,     server_default=func.now(), nullable=False)

    client:     Mapped["Client"] = relationship("Client", back_populates="webhooks")
    deliveries: Mapped[list["WebhookDelivery"]] = relationship("WebhookDelivery", back_populates="webhook", lazy="select")

    def listens_to(self, event: str) -> bool:
        if self.events == "*":
            return True
        return event in [e.strip() for e in self.events.split(",")]

    def __repr__(self) -> str:
        return f"<Webhook {self.url} events={self.events}>"


# ── Uploads multipart ───────────────────────────────────────────────────────────
class MultipartUpload(Base):
    """
    Session d'upload par morceaux — pour les gros fichiers (vidéos, archives)
    ou les réseaux instables. Persistée en base : survit à un redémarrage API.
    Le client pousse chaque part séparément puis appelle /complete.
    """
    __tablename__ = "multipart_uploads"

    id:                Mapped[str]      = mapped_column(String(36),  primary_key=True, default=gen_uuid)
    client_id:         Mapped[str|None] = mapped_column(String(36),  ForeignKey("clients.id"), nullable=True, index=True)
    owner_user_id:     Mapped[str]      = mapped_column(String(255), nullable=False, index=True)
    category:          Mapped[str]      = mapped_column(String(50),  nullable=False)
    original_filename: Mapped[str|None] = mapped_column(String(512), nullable=True)
    folder:            Mapped[str|None] = mapped_column(String(512), nullable=True)
    tags:              Mapped[dict|None] = mapped_column(JSON,       nullable=True)
    mime_hint:         Mapped[str|None] = mapped_column(String(128), nullable=True)
    part_size:         Mapped[int]      = mapped_column(Integer,     nullable=False)
    status:            Mapped[str]      = mapped_column(String(20),  nullable=False, default="active")  # active/completed/aborted
    created_at:        Mapped[datetime] = mapped_column(DateTime,    server_default=func.now(), nullable=False)
    expires_at:        Mapped[datetime] = mapped_column(DateTime,    nullable=False)

    parts: Mapped[list["MultipartPart"]] = relationship("MultipartPart", back_populates="upload", lazy="select")

    def __repr__(self) -> str:
        return f"<MultipartUpload {self.id} cat={self.category} {self.status}>"


class MultipartPart(Base):
    """Un morceau d'upload — objet stocké sous .multipart/{upload_id}/part-N."""
    __tablename__ = "multipart_parts"

    id:              Mapped[int]      = mapped_column(Integer,     primary_key=True, autoincrement=True)
    upload_id:       Mapped[str]      = mapped_column(String(36),  ForeignKey("multipart_uploads.id"), nullable=False, index=True)
    part_number:     Mapped[int]      = mapped_column(Integer,     nullable=False)
    size_bytes:      Mapped[int]      = mapped_column(Integer,     nullable=False)
    checksum_sha256: Mapped[str]      = mapped_column(String(64),  nullable=False)
    stored_path:     Mapped[str]      = mapped_column(String(1024),nullable=False)
    created_at:      Mapped[datetime] = mapped_column(DateTime,    server_default=func.now(), nullable=False)

    upload: Mapped["MultipartUpload"] = relationship("MultipartUpload", back_populates="parts")

    def __repr__(self) -> str:
        return f"<MultipartPart upload={self.upload_id} #{self.part_number}>"


class WebhookDelivery(Base):
    """Journal des tentatives de livraison webhook."""
    __tablename__ = "webhook_deliveries"

    id:              Mapped[int]       = mapped_column(Integer,    primary_key=True, autoincrement=True)
    webhook_id:      Mapped[str]       = mapped_column(String(36), ForeignKey("webhooks.id"), nullable=False, index=True)
    event:           Mapped[str]       = mapped_column(String(50), nullable=False)
    payload:         Mapped[str|None]  = mapped_column(Text,       nullable=True)
    response_status: Mapped[int|None]  = mapped_column(Integer,    nullable=True)
    attempts:        Mapped[int]       = mapped_column(Integer,    default=1, nullable=False)
    success:         Mapped[bool]      = mapped_column(Boolean,    default=False, nullable=False)
    error:           Mapped[str|None]  = mapped_column(String(512),nullable=True)
    attempted_at:    Mapped[datetime]  = mapped_column(DateTime,   server_default=func.now(), nullable=False)

    webhook: Mapped["Webhook"] = relationship("Webhook", back_populates="deliveries")

    def __repr__(self) -> str:
        return f"<WebhookDelivery webhook={self.webhook_id} event={self.event} ok={self.success}>"
