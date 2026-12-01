from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    encrypt_api_key,
    hash_password_pbkdf2,
    mask_api_key,
    require_current_user,
    validate_password_strength,
    verify_password,
)
from app.models.entities import User, UserApiKey
from app.schemas.database import (
    ApiKeyVaultItem,
    ApiKeyVaultRequest,
    ChangePasswordRequest,
    UserLoginRequest,
    UserRegisterRequest,
    UserResponse,
)

router = APIRouter(prefix="/api/users", tags=["Users, JWT Auth & AES-256 Key Vault"])

ALLOWED_VAULT_PROVIDERS = {"gemini", "groq", "openrouter", "openai", "xai", "perplexity"}


def _to_user_response(u: User, include_token: bool = False) -> UserResponse:
    token: Optional[str] = None
    if include_token:
        token = create_access_token(
            user_id=u.user_id,
            email=u.email,
            name=u.name,
            expires_minutes=settings.JWT_EXPIRE_MINUTES
        )
    return UserResponse(
        user_id=u.user_id,
        name=u.name,
        email=u.email,
        course_count=len(u.courses or []),
        created_at=u.created_at,
        access_token=token,
        token_type="bearer"
    )


@router.get("/", response_model=List[UserResponse])
def list_users(db: Session = Depends(get_db)):
    """
    Lists all registered educator profiles on the platform along with their saved course counts.
    """
    users = db.query(User).order_by(User.user_id.asc()).all()
    return [_to_user_response(u, include_token=False) for u in users]


@router.get("/me", response_model=UserResponse)
def get_authenticated_profile(current_user: User = Depends(require_current_user)):
    """
    JWT-Protected Endpoint: Returns the currently authenticated educator profile verified via Bearer JWT.
    """
    return _to_user_response(current_user, include_token=False)


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register_user(payload: UserRegisterRequest, db: Session = Depends(get_db)):
    """
    Registers a new educator account with PBKDF2-HMAC-SHA256 salted password hashing
    and issues an HS256 JWT Bearer session token (Proposal Page 17 & 20).
    """
    clean_email = payload.email.strip().lower()
    existing = db.query(User).filter(User.email == clean_email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"An educator account with email '{clean_email}' is already registered."
        )

    is_strong, missing_rules = validate_password_strength(payload.password)
    if not is_strong:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Password does not meet security requirements: needs {', '.join(missing_rules)}."
        )

    new_user = User(
        name=payload.name.strip(),
        email=clean_email,
        password_hash=hash_password_pbkdf2(payload.password)
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return _to_user_response(new_user, include_token=True)


@router.post("/login", response_model=UserResponse)
def login_user(payload: UserLoginRequest, db: Session = Depends(get_db)):
    """
    Authenticates an educator account by email and password, upgrades legacy hashes to
    PBKDF2-HMAC-SHA256 transparently, and issues a signed HS256 JWT session token.
    """
    clean_email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == clean_email).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No educator account found with email '{clean_email}'."
        )

    is_valid, needs_upgrade = verify_password(payload.password, user.password_hash)
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid password for this educator account."
        )

    if needs_upgrade:
        user.password_hash = hash_password_pbkdf2(payload.password)
        db.commit()
        db.refresh(user)

    return _to_user_response(user, include_token=True)


@router.post("/change-password")
def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(require_current_user),
    db: Session = Depends(get_db)
):
    """
    JWT-Protected Endpoint: Verifies current password and re-hashes the new password with PBKDF2-HMAC-SHA256.
    """
    is_valid, _ = verify_password(payload.current_password, current_user.password_hash)
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect."
        )
    is_strong, missing_rules = validate_password_strength(payload.new_password)
    if not is_strong:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"New password does not meet security requirements: needs {', '.join(missing_rules)}."
        )
    current_user.password_hash = hash_password_pbkdf2(payload.new_password)
    db.commit()
    return {"status": "success", "message": "Password updated and secured with PBKDF2-HMAC-SHA256."}


@router.get("/vault/keys", response_model=List[ApiKeyVaultItem])
def list_encrypted_api_keys(
    current_user: User = Depends(require_current_user),
    db: Session = Depends(get_db)
):
    """
    JWT-Protected Endpoint: Lists the educator's stored BYOK AI provider keys (masked hints only;
    plaintext secrets are never returned).
    """
    rows = db.query(UserApiKey).filter(
        UserApiKey.user_id == current_user.user_id
    ).order_by(UserApiKey.provider.asc()).all()
    return [
        ApiKeyVaultItem(
            key_id=r.key_id,
            provider=r.provider,
            key_hint=r.key_hint,
            encryption_cipher="AES-256-GCM",
            updated_at=r.updated_at
        )
        for r in rows
    ]


@router.post("/vault/keys", response_model=ApiKeyVaultItem, status_code=status.HTTP_201_CREATED)
def upsert_encrypted_api_key(
    payload: ApiKeyVaultRequest,
    current_user: User = Depends(require_current_user),
    db: Session = Depends(get_db)
):
    """
    JWT-Protected Endpoint: Encrypts an educator's BYOK AI provider key with AES-256-GCM
    before storing it at rest in SQLite (`user_api_keys`).
    """
    prov = (payload.provider or "").strip().lower()
    if prov not in ALLOWED_VAULT_PROVIDERS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported provider '{prov}'. Allowed: {sorted(ALLOWED_VAULT_PROVIDERS)}"
        )

    encrypted_blob = encrypt_api_key(payload.api_key)
    hint = mask_api_key(payload.api_key)

    existing = db.query(UserApiKey).filter(
        UserApiKey.user_id == current_user.user_id,
        UserApiKey.provider == prov
    ).first()
    if existing:
        existing.encrypted_key = encrypted_blob
        existing.key_hint = hint
        db.commit()
        db.refresh(existing)
        row = existing
    else:
        row = UserApiKey(
            user_id=current_user.user_id,
            provider=prov,
            encrypted_key=encrypted_blob,
            key_hint=hint
        )
        db.add(row)
        db.commit()
        db.refresh(row)

    return ApiKeyVaultItem(
        key_id=row.key_id,
        provider=row.provider,
        key_hint=row.key_hint,
        encryption_cipher="AES-256-GCM",
        updated_at=row.updated_at
    )


@router.delete("/vault/keys/{provider}")
def delete_encrypted_api_key(
    provider: str,
    current_user: User = Depends(require_current_user),
    db: Session = Depends(get_db)
):
    """
    JWT-Protected Endpoint: Deletes an educator's encrypted API key for a provider.
    """
    prov = (provider or "").strip().lower()
    row = db.query(UserApiKey).filter(
        UserApiKey.user_id == current_user.user_id,
        UserApiKey.provider == prov
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail=f"No encrypted key stored for provider '{prov}'.")
    db.delete(row)
    db.commit()
    return {"status": "deleted", "provider": prov}


@router.get("/{user_id}", response_model=UserResponse)
def get_user_profile(user_id: int, db: Session = Depends(get_db)):
    """
    Retrieves an educator profile by user_id.
    """
    user = db.query(User).filter(User.user_id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail=f"User ID {user_id} not found.")
    return _to_user_response(user, include_token=False)
