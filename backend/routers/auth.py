from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.auth import create_access_token, get_current_user, hash_password, verify_password
from backend.database import generate_prefixed_id, get_db
from backend.models import PatientMaster, UserMaster
from backend.schemas import LoginRequest, RegisterRequest, TokenResponse, UserOut
from backend.utils.audit import commit_standalone_audit, log_action

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _authenticate(db: Session, username: str, password: str) -> TokenResponse:
    cleaned_username = username.strip()
    user = (
        db.query(UserMaster)
        .filter(func.lower(UserMaster.username) == cleaned_username.lower())
        .first()
    )
    if not user or not verify_password(password, user.password_hash):
        commit_standalone_audit(
            user=None,
            action="LOGIN_FAILED",
            entity_type="User",
            entity_id=None,
            details=f"Invalid credentials for username '{cleaned_username}'.",
            success=False,
            username_override=cleaned_username,
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )
    if user.status != "Active":
        commit_standalone_audit(
            user=user,
            action="LOGIN_FAILED",
            entity_type="User",
            entity_id=str(user.user_id),
            details="Login blocked because user account is inactive.",
            success=False,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User account is inactive.",
        )
    log_action(
        db,
        user,
        "LOGIN_SUCCESS",
        entity_type="User",
        entity_id=str(user.user_id),
        details=f"Signed in as {user.role}.",
        success=True,
    )
    db.commit()
    token = create_access_token(user)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)):
    """Authenticate user with JSON credentials and issue a JWT token."""
    return _authenticate(db, payload.username, payload.password)


@router.post("/token", response_model=TokenResponse)
def login_form(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """OAuth2 password flow endpoint for Swagger UI Authorize compatibility."""
    return _authenticate(db, form_data.username, form_data.password)


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)):
    """Public self-registration creating a new Patient record and Patient user account."""
    existing_user = (
        db.query(UserMaster)
        .filter(func.lower(UserMaster.username) == payload.username.lower())
        .first()
    )
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This username is already taken. Please choose another.",
        )

    try:
        patient_id = generate_prefixed_id(db, PatientMaster, PatientMaster.patient_id, "PAT")
        patient = PatientMaster(
            patient_id=patient_id,
            name=payload.name,
            age=payload.age,
            gender=payload.gender,
            phone=payload.phone,
            address=payload.address,
        )
        db.add(patient)
        db.flush()

        # Server-forced role="Patient" and status="Active"; never trust client-supplied role/status.
        user = UserMaster(
            name=payload.name,
            username=payload.username,
            password_hash=hash_password(payload.password),
            role="Patient",
            status="Active",
            patient_id=patient.patient_id,
        )
        db.add(user)
        db.flush()
        log_action(
            db,
            user,
            "PATIENT_REGISTERED",
            entity_type="Patient",
            entity_id=patient.patient_id,
            details=f"Self-registered patient '{patient.name}'.",
            success=True,
        )
        db.commit()
        db.refresh(user)
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise

    token = create_access_token(user)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def get_me(current_user: UserMaster = Depends(get_current_user)):
    """Return profile details of the currently authenticated user."""
    return current_user
