import hashlib
import os
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import sessionmaker, Session
from app.core.config import settings
from app.models.entities import Base, User

# Normalize cloud PostgreSQL URLs (Render/Neon/Railway may inject 'postgres://' or wrap in quotes)
_db_url = (settings.DATABASE_URL or "sqlite:///./scholar_ai.db").strip().strip("'\"")
if _db_url.startswith("postgres://"):
    _db_url = _db_url.replace("postgres://", "postgresql://", 1)

if _db_url.startswith("sqlite:///"):
    _sqlite_path = _db_url.replace("sqlite:///", "", 1)
    if _sqlite_path and _sqlite_path != ":memory:":
        _parent = os.path.dirname(os.path.abspath(_sqlite_path))
        if _parent:
            os.makedirs(_parent, exist_ok=True)

# Configure SQLite check_same_thread if using SQLite
connect_args = {"check_same_thread": False} if "sqlite" in _db_url else {}

engine = create_engine(
    _db_url,
    connect_args=connect_args,
    pool_pre_ping=True,
    echo=False
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def hash_password(password: str) -> str:
    """PBKDF2-HMAC-SHA256 salted password hash (200,000 iterations) for educator authentication."""
    import base64
    import secrets
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return f"pbkdf2_sha256$200000${base64.urlsafe_b64encode(salt).decode('ascii')}${base64.urlsafe_b64encode(dk).decode('ascii')}"


def get_db():
    """
    FastAPI dependency yielding a database session.
    """
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db():
    """
    Initializes database tables and seeds default multi-user educator accounts if none exist.
    """
    Base.metadata.create_all(bind=engine)

    # Dialect-agnostic migration (works on both SQLite and PostgreSQL): ensure courses.source_type exists
    cols = [c["name"] for c in inspect(engine).get_columns("courses")]
    if "source_type" not in cols:
        with engine.begin() as conn:
            conn.execute(text("ALTER TABLE courses ADD COLUMN source_type VARCHAR(30) DEFAULT 'self_made'"))
            conn.execute(text("UPDATE courses SET source_type = 'community_saved' WHERE course_title LIKE '%(Cloned Copy)%'"))

    seed_accounts = [
        ("Goo Wen Zhan (Lead Educator)", "wen.zhan@scholar.ai", "scholar123"),
        ("Assoc. Prof. Dr Sim Tze Ying", "sim.tzeying@sunway.edu.my", "scholar123"),
        ("Dr. Alan Turing (Visiting Faculty)", "turing@scholar.ai", "scholar123"),
        ("Guest Educator (Evaluation Account)", "tester@scholar.ai", "ScholarAI!2026"),
    ]

    db = SessionLocal()
    try:
        # Update legacy default user if present so ID #1 has a clean institutional name
        first_user = db.query(User).filter(User.user_id == 1).first()
        if first_user and first_user.email == "educator@scholar.ai":
            first_user.name = seed_accounts[0][0]
            first_user.email = seed_accounts[0][1]
            first_user.password_hash = hash_password(seed_accounts[0][2])
            db.commit()

        for name, email, pwd in seed_accounts:
            existing = db.query(User).filter(User.email == email).first()
            if not existing:
                db.add(User(
                    name=name,
                    email=email,
                    password_hash=hash_password(pwd)
                ))
        db.commit()
    finally:
        db.close()
