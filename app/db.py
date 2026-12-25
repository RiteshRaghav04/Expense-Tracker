import os
from sqlalchemy import (CheckConstraint, Column, Date, Index, Integer, Numeric,
                        String, UniqueConstraint, create_engine, inspect, text)
from sqlalchemy.orm import declarative_base, sessionmaker

URL = os.getenv("DATABASE_URL", "sqlite:///finance.db")
# Neon and Render give postgres:// or postgresql:// URLs
for prefix in ("postgres://", "postgresql://"):
    if URL.startswith(prefix):
        URL = "postgresql+psycopg://" + URL[len(prefix):]

engine = create_engine(URL)
Session = sessionmaker(engine)
Base = declarative_base()


class Transaction(Base):
    __tablename__ = "transactions"
    id = Column(Integer, primary_key=True)
    date = Column(Date, nullable=False)
    description = Column(String(200), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    kind = Column(String(7), nullable=False)
    category = Column(String(30), nullable=False)
    mode = Column(String(6), nullable=False, default="Online", server_default="Online")
    __table_args__ = (
        CheckConstraint("amount > 0"),
        CheckConstraint("kind IN ('income','expense')"),
        UniqueConstraint("date", "description", "amount", "kind"),
        Index("ix_transactions_date", "date"),
    )


class Budget(Base):
    __tablename__ = "budgets"
    category = Column(String(30), primary_key=True)
    amount = Column(Numeric(12, 2), nullable=False)
    __table_args__ = (CheckConstraint("amount > 0"),)


class Subscription(Base):
    __tablename__ = "subscriptions"
    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    cycle = Column(String(7), nullable=False)
    next_due = Column(Date, nullable=False)
    due_day = Column(Integer, nullable=False)


class Emi(Base):
    __tablename__ = "emis"
    id = Column(Integer, primary_key=True)
    name = Column(String(80), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    next_due = Column(Date, nullable=False)
    due_day = Column(Integer, nullable=False)
    months_left = Column(Integer, nullable=False)


class Saving(Base):
    __tablename__ = "savings"
    id = Column(Integer, primary_key=True)
    date = Column(Date, nullable=False)
    kind = Column(String(20), nullable=False)
    name = Column(String(80), nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)


Base.metadata.create_all(engine)
# Upgrade databases made by the earlier version
if "mode" not in [c["name"] for c in inspect(engine).get_columns("transactions")]:
    with engine.begin() as con:
        con.execute(text("ALTER TABLE transactions ADD COLUMN mode VARCHAR(6) NOT NULL DEFAULT 'Online'"))
