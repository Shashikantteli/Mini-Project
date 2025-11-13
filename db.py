from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base
from sqlalchemy.engine.url import make_url
import os

DATABASE_URL = os.getenv("DATABASE_URL")
if DATABASE_URL and DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg2://", 1)
engine = None
connect_args = {}

# Determine the correct engine configuration
if DATABASE_URL:
    url = make_url(DATABASE_URL)
    if url.get_dialect().name == "sqlite":
        # Ensure SQLite works across threads when used via environment variable
        connect_args = {"check_same_thread": False}
    engine = create_engine(
        DATABASE_URL,
        echo=False,
        future=True,
        pool_pre_ping=True,
        connect_args=connect_args,
    )
else:
    # Default to SQLite file for local development
    if os.path.exists("/tmp"):
        db_path = "/tmp/data.db"
    else:
        db_path = os.path.join(os.path.dirname(__file__), "data.db")

    DATABASE_URL = f"sqlite:///{db_path}"
    connect_args = {"check_same_thread": False}
    engine = create_engine(
        DATABASE_URL,
        echo=False,
        future=True,
        pool_pre_ping=True,
        connect_args=connect_args,
    )

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)
Base = declarative_base()


def init_db():
    from models import Transaction, User, UploadHistory  # noqa: F401

    # Create all tables
    Base.metadata.create_all(bind=engine)

    # Run lightweight migrations only for SQLite databases
    if engine.dialect.name != "sqlite":
        return

    with engine.begin() as conn:
        try:
            # Check if user_id column exists in transactions table
            result = conn.execute(text("PRAGMA table_info(transactions)"))
            columns = [row[1] for row in result]

            if "user_id" not in columns:
                print("Migrating database: adding user_id column to transactions...")
                conn.execute(text("ALTER TABLE transactions ADD COLUMN user_id INTEGER"))
                print("Migration completed: user_id column added to transactions")
        except Exception as e:
            print(f"Migration check (transactions): {e}")

        # Migrate users table - add new columns if they don't exist
        try:
            result = conn.execute(text("PRAGMA table_info(users)"))
            user_columns = [row[1] for row in result]

            new_columns = {
                "email": "VARCHAR(255)",
                "full_name": "VARCHAR(255)",
                "phone": "VARCHAR(50)",
                "gender": "VARCHAR(20)",
                "created_at": "DATETIME",
                "updated_at": "DATETIME",
            }

            for col_name, col_type in new_columns.items():
                if col_name not in user_columns:
                    print(f"Migrating database: adding {col_name} column to users...")
                    # SQLite doesn't support adding NOT NULL columns with defaults easily
                    # So we add them as nullable first
                    if col_name in ["created_at", "updated_at"]:
                        conn.execute(text(f"ALTER TABLE users ADD COLUMN {col_name} DATETIME"))
                    else:
                        conn.execute(text(f"ALTER TABLE users ADD COLUMN {col_name} {col_type}"))
                    print(f"Migration completed: {col_name} column added to users")
        except Exception as e:
            print(f"Migration check (users): {e}")

        # Ensure upload_history table exists (should be created by create_all, but double-check)
        try:
            conn.execute(text("SELECT 1 FROM upload_history LIMIT 1"))
        except Exception:
            # Table doesn't exist, create_all should have created it
            print("Note: upload_history table will be created if needed")
            pass


def get_session():
    return SessionLocal()


