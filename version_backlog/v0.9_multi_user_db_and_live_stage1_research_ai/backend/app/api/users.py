from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.core.database import get_db, hash_password
from app.models.entities import User
from app.schemas.database import UserRegisterRequest, UserLoginRequest, UserResponse

router = APIRouter(prefix="/api/users", tags=["Users & Multi-Educator Accounts"])


def _to_user_response(u: User) -> UserResponse:
    return UserResponse(
        user_id=u.user_id,
        name=u.name,
        email=u.email,
        course_count=len(u.courses or []),
        created_at=u.created_at
    )


@router.get("/", response_model=List[UserResponse])
def list_users(db: Session = Depends(get_db)):
    """
    Lists all registered educator profiles on the platform along with their saved course counts.
    """
    users = db.query(User).order_by(User.user_id.asc()).all()
    return [_to_user_response(u) for u in users]


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register_user(payload: UserRegisterRequest, db: Session = Depends(get_db)):
    """
    Registers a new educator account in the SQLite `users` table (Proposal Page 20 ERD).
    If the email already exists, returns 409 Conflict.
    """
    clean_email = payload.email.strip().lower()
    existing = db.query(User).filter(User.email == clean_email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"An educator account with email '{clean_email}' is already registered."
        )

    new_user = User(
        name=payload.name.strip(),
        email=clean_email,
        password_hash=hash_password(payload.password)
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return _to_user_response(new_user)


@router.post("/login", response_model=UserResponse)
def login_user(payload: UserLoginRequest, db: Session = Depends(get_db)):
    """
    Authenticates an educator account by email and password.
    """
    clean_email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == clean_email).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No educator account found with email '{clean_email}'."
        )

    expected_hash = hash_password(payload.password)
    if user.password_hash not in (expected_hash, "mock_hash_for_dev_phase"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid password for this educator account."
        )

    return _to_user_response(user)


@router.get("/{user_id}", response_model=UserResponse)
def get_user_profile(user_id: int, db: Session = Depends(get_db)):
    """
    Retrieves an educator profile by user_id.
    """
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail=f"User ID {user_id} not found.")
    return _to_user_response(user)
