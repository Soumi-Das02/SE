from datetime import datetime, timedelta, timezone
import os
from typing import Callable

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from backend.database import get_db
from backend.models import UserMaster
from backend.utils.audit import commit_standalone_audit

SECRET_KEY = os.getenv("LAB_JWT_SECRET", "medlab-dev-secret-key-change-in-production")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_HOURS = 12

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")


def hash_password(password: str) -> str:
    """Hash a plain-text password using bcrypt."""
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plain-text password against a bcrypt hash."""
    try:
        return bcrypt.checkpw(plain_password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user: UserMaster) -> str:
    """Generate a signed JWT token embedding user_id, username, role, and patient_id."""
    expire = datetime.now(timezone.utc) + timedelta(hours=ACCESS_TOKEN_EXPIRE_HOURS)
    payload = {
        "sub": user.username,
        "user_id": user.user_id,
        "role": user.role,
        "name": user.name,
        "patient_id": user.patient_id,
        "exp": expire,
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> UserMaster:
    """Decode JWT token and return the active UserMaster record."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired authentication token.",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str | None = payload.get("sub")
        if not username:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = db.query(UserMaster).filter(UserMaster.username == username).first()
    if not user or user.status != "Active":
        raise credentials_exception
    return user


def require_roles(*allowed_roles: str) -> Callable:
    """Dependency factory enforcing role-based access control (HTTP 403)."""
    def _role_checker(
        request: Request,
        current_user: UserMaster = Depends(get_current_user),
    ) -> UserMaster:
        if current_user.role not in allowed_roles:
            commit_standalone_audit(
                user=current_user,
                action="ACCESS_DENIED",
                entity_type="Endpoint",
                entity_id=f"{request.method} {request.url.path}",
                details=f"Role '{current_user.role}' denied access to {request.method} {request.url.path}.",
                success=False,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Role '{current_user.role}' is not authorized for this resource.",
            )
        return current_user

    return _role_checker
