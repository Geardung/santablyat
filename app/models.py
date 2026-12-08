from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class Settings(Base):
    __tablename__ = "settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reveal_at: Mapped[datetime | None] = mapped_column(nullable=True)
    budget_rub: Mapped[int] = mapped_column(Integer, nullable=False, default=1000)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    token: Mapped[str] = mapped_column(String(32), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    about: Mapped[str] = mapped_column(Text, nullable=False)
    wishes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    budget_confirmed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    telegram_id: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow, onupdate=utcnow, nullable=False)

    giving_pair: Mapped["Pair | None"] = relationship(
        back_populates="giver", foreign_keys="Pair.giver_id", uselist=False
    )
    receiving_pair: Mapped["Pair | None"] = relationship(
        back_populates="recipient", foreign_keys="Pair.recipient_id", uselist=False
    )


class Pair(Base):
    __tablename__ = "pairs"
    __table_args__ = (UniqueConstraint("giver_id", name="uq_pairs_giver"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    giver_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    recipient_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)

    giver: Mapped[User] = relationship(back_populates="giving_pair", foreign_keys=[giver_id])
    recipient: Mapped[User] = relationship(
        back_populates="receiving_pair", foreign_keys=[recipient_id]
    )
    messages: Mapped[list["Message"]] = relationship(back_populates="pair")


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    pair_id: Mapped[int] = mapped_column(ForeignKey("pairs.id"), nullable=False, index=True)
    sender_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(default=utcnow, nullable=False)
    read_at: Mapped[datetime | None] = mapped_column(nullable=True)

    pair: Mapped[Pair] = relationship(back_populates="messages")
