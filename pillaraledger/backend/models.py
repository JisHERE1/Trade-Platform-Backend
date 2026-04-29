from sqlalchemy import (
    Column,
    Integer,
    String,
    DateTime,
    ForeignKey,
    Text,
    JSON,
    Boolean,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship
from database import Base
from datetime import datetime


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, nullable=False, index=True)
    xero_token = Column(JSON, nullable=True)
    xero_tenant_id = Column(String, nullable=True)
    practice_name = Column(String, nullable=True)
    phone = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    clients = relationship("Client", back_populates="user", cascade="all, delete-orphan")
    email_logs = relationship(
        "EmailLog", back_populates="user", cascade="all, delete-orphan"
    )


class Client(Base):
    __tablename__ = "clients"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    xero_contact_id = Column(String, nullable=True)
    name = Column(String, nullable=False)
    email = Column(String, nullable=True)
    status = Column(String, default="amber", nullable=False)  # amber / red / green
    unpaid_invoice_count = Column(Integer, default=0)
    chases_sent = Column(Integer, default=0)
    last_chase_sent = Column(DateTime, nullable=True)
    docs_received = Column(Boolean, default=False)

    user = relationship("User", back_populates="clients")
    email_logs = relationship(
        "EmailLog", back_populates="client", cascade="all, delete-orphan"
    )

    __table_args__ = (
        UniqueConstraint("user_id", "xero_contact_id", name="uq_user_xero_contact"),
    )


class EmailLog(Base):
    __tablename__ = "email_logs"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    client_id = Column(Integer, ForeignKey("clients.id"), nullable=False)
    email_body = Column(Text, nullable=True)
    sent_at = Column(DateTime, default=datetime.utcnow)
    chase_number = Column(Integer, nullable=False)

    user = relationship("User", back_populates="email_logs")
    client = relationship("Client", back_populates="email_logs")
