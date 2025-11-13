from sqlalchemy import Column, Integer, String, Float, Date, DateTime, Index, ForeignKey
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func
from db import Base
import hashlib


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True)
    username = Column(String(128), unique=True, index=True, nullable=False)
    password_hash = Column(String(256), nullable=False)
    email = Column(String(255), nullable=True)
    full_name = Column(String(255), nullable=True)
    phone = Column(String(50), nullable=True)
    gender = Column(String(20), nullable=True)  # male, female, other
    created_at = Column(DateTime, server_default=func.now(), nullable=False)
    updated_at = Column(DateTime, server_default=func.now(), onupdate=func.now(), nullable=False)
    # relationships
    transactions = relationship("Transaction", back_populates="user", cascade="all, delete-orphan")
    uploads = relationship("UploadHistory", back_populates="user", cascade="all, delete-orphan")


class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True)
    date = Column(Date, index=True, nullable=False)
    description = Column(String(512), index=True, nullable=False)
    amount = Column(Float, nullable=False)
    txn_type = Column(String(16), nullable=False)  # debit or credit
    category = Column(String(64), index=True, nullable=False, default="Uncategorized")
    txn_hash = Column(String(64), index=True, nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=True)
    
    # Make hash unique per user (composite unique constraint)
    __table_args__ = (
        Index('ix_transactions_user_hash', 'user_id', 'txn_hash', unique=True),
    )

    user = relationship("User", back_populates="transactions")

    @staticmethod
    def compute_hash(date_obj, description, amount, user_id=None):
        user_part = str(user_id) if user_id is not None else "global"
        key = f"{user_part}|{date_obj.isoformat()}|{description.strip().lower()}|{amount:.2f}"
        return hashlib.sha256(key.encode("utf-8")).hexdigest()


Index("ix_transactions_date_category", Transaction.date, Transaction.category)


class UploadHistory(Base):
    __tablename__ = "upload_history"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    filename = Column(String(255), nullable=False)
    original_filename = Column(String(255), nullable=False)
    file_path = Column(String(512), nullable=False)
    file_size = Column(Integer, nullable=True)  # in bytes
    file_type = Column(String(50), nullable=True)  # pdf, csv, xlsx
    transaction_count = Column(Integer, default=0, nullable=False)
    status = Column(String(50), default="completed", nullable=False)  # completed, failed, processing
    uploaded_at = Column(DateTime, server_default=func.now(), nullable=False)
    
    user = relationship("User", back_populates="uploads")


