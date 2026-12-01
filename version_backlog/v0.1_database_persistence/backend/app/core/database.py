from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from app.core.config import settings
from app.models.entities import Base, User

# Configure SQLite check_same_thread if using SQLite
connect_args = {"check_same_thread": False} if "sqlite" in settings.DATABASE_URL else {}

engine = create_engine(
    settings.DATABASE_URL,
    connect_args=connect_args,
    echo=False
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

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
    Initializes database tables and creates a default educator user if none exists.
    """
    Base.metadata.create_all(bind=engine)
    
    # Seed default educator user for development/demo
    db = SessionLocal()
    try:
        default_user = db.query(User).filter(User.email == "educator@scholar.ai").first()
        if not default_user:
            default_user = User(
                name="Dr. Scholar Lead",
                email="educator@scholar.ai",
                password_hash="mock_hash_for_dev_phase"
            )
            db.add(default_user)
            db.commit()
            db.refresh(default_user)
    finally:
        db.close()
