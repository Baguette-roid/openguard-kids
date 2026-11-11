from datetime import datetime, timezone

from sqlalchemy import ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now():
    return datetime.now(timezone.utc)


class Parent(Base):
    __tablename__ = "parents"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True)
    pw_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(16), default="parent")  # parent | admin
    failed_logins: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None]
    children: Mapped[list["Child"]] = relationship(back_populates="parent")


class Child(Base):
    __tablename__ = "children"
    id: Mapped[int] = mapped_column(primary_key=True)
    parent_id: Mapped[int] = mapped_column(ForeignKey("parents.id"), index=True)
    name: Mapped[str] = mapped_column(String(64))
    birth_year: Mapped[int]
    parent: Mapped[Parent] = relationship(back_populates="children")
    devices: Mapped[list["Device"]] = relationship(back_populates="child")


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[int] = mapped_column(primary_key=True)
    child_id: Mapped[int] = mapped_column(ForeignKey("children.id"), index=True)
    fingerprint: Mapped[str] = mapped_column(String(128))
    hostname: Mapped[str] = mapped_column(String(128))
    secret_hash: Mapped[str] = mapped_column(String(255))
    policy_key: Mapped[str] = mapped_column(String(128))
    revoked: Mapped[bool] = mapped_column(default=False)
    last_seen: Mapped[datetime | None]
    child: Mapped[Child] = relationship(back_populates="devices")


class PairingCode(Base):
    __tablename__ = "pairing_codes"
    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    child_id: Mapped[int] = mapped_column(ForeignKey("children.id"))
    expires_at: Mapped[datetime]
    used: Mapped[bool] = mapped_column(default=False)


class PolicyRow(Base):
    __tablename__ = "policies"
    id: Mapped[int] = mapped_column(primary_key=True)
    child_id: Mapped[int] = mapped_column(ForeignKey("children.id"), index=True)
    version: Mapped[int]
    body: Mapped[str] = mapped_column(Text)  # Policy JSON
    __table_args__ = (UniqueConstraint("child_id", "version"),)


class EventRow(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    idem_key: Mapped[str] = mapped_column(String(64), unique=True)
    ts: Mapped[int]
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"))
    child_id: Mapped[int] = mapped_column(ForeignKey("children.id"))
    type: Mapped[str] = mapped_column(String(32))
    subject: Mapped[str] = mapped_column(String(253))
    duration_sec: Mapped[int] = mapped_column(Integer, default=0)
    policy_id: Mapped[int]
    __table_args__ = (Index("ix_events_child_ts", "child_id", "ts"),)


class ChildRequest(Base):
    __tablename__ = "child_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    child_id: Mapped[int] = mapped_column(ForeignKey("children.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))  # more_time | unblock
    subject: Mapped[str] = mapped_column(String(253), default="")
    status: Mapped[str] = mapped_column(String(16), default="pending")
    reply: Mapped[str] = mapped_column(String(255), default="")
    created_at: Mapped[datetime] = mapped_column(default=now)


class CommandRow(Base):
    __tablename__ = "commands"
    id: Mapped[int] = mapped_column(primary_key=True)
    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    minutes: Mapped[int] = mapped_column(default=0)
    delivered: Mapped[bool] = mapped_column(default=False)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    child_id: Mapped[int | None] = mapped_column(ForeignKey("children.id"), index=True)
    actor: Mapped[str] = mapped_column(String(255))
    ip: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    old_value: Mapped[str] = mapped_column(Text, default="")
    new_value: Mapped[str] = mapped_column(Text, default="")
    ts: Mapped[datetime] = mapped_column(default=now)
