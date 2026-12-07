"""Database setup and tables: documents, invoices, processing_history."""
import os
from datetime import datetime, timezone

from dotenv import load_dotenv
from sqlalchemy import (JSON, Boolean, Column, DateTime, Float, ForeignKey,
                        Integer, String, Text, create_engine)
from sqlalchemy.orm import declarative_base, relationship, sessionmaker

load_dotenv()
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./data/app.db")
_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_engine(DATABASE_URL, connect_args=_args, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
Base = declarative_base()


def now():
    return datetime.now(timezone.utc)


class Document(Base):
    __tablename__ = "documents"
    id = Column(Integer, primary_key=True)
    filename = Column(String(500), nullable=False)
    stored_path = Column(String(1000))
    file_type = Column(String(20), index=True)
    sha256 = Column(String(64), index=True)
    # queued | processing | completed | needs_review | failed
    status = Column(String(20), default="queued", index=True)
    error = Column(Text)
    page_count = Column(Integer, default=0)
    full_text = Column(Text)
    pages = Column(JSON)
    warnings = Column(JSON)
    seconds = Column(Float)
    embedding = Column(JSON)
    created_at = Column(DateTime(timezone=True), default=now, index=True)
    updated_at = Column(DateTime(timezone=True), default=now, onupdate=now)
    invoices = relationship("Invoice", back_populates="document",
                            cascade="all, delete-orphan")
    history = relationship("ProcessingHistory", back_populates="document",
                           cascade="all, delete-orphan",
                           order_by="ProcessingHistory.id")



class Invoice(Base):
    __tablename__ = "invoices"
    id = Column(Integer, primary_key=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    invoice_number = Column(String(200), index=True)
    invoice_date = Column(String(20), index=True)
    supplier_name = Column(String(500), index=True)
    customer_name = Column(String(500), index=True)
    subtotal = Column(Float)
    tax = Column(Float)
    total = Column(Float, index=True)
    currency = Column(String(10))
    line_items = Column(JSON)
    confidence = Column(JSON)
    ungrounded_fields = Column(JSON)
    validation_issues = Column(JSON)
    needs_review = Column(Boolean, default=False, index=True)
    corrected = Column(Boolean, default=False)
    embedding = Column(JSON)
    created_at = Column(DateTime(timezone=True), default=now)
    updated_at = Column(DateTime(timezone=True), default=now, onupdate=now)
    document = relationship("Document", back_populates="invoices")


class ProcessingHistory(Base):
    __tablename__ = "processing_history"
    id = Column(Integer, primary_key=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), index=True)
    event = Column(String(50))
    detail = Column(Text)
    created_at = Column(DateTime(timezone=True), default=now)
    document = relationship("Document", back_populates="history")


def init_db():
    Base.metadata.create_all(engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()