from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core import rate_limit
from app.core.db import get_db
from app.core.security import verify_password
from app.core.jwt import create_access_token
from app.models.Alchemy_models import User
from app.repo.crud import get_user_by_username
from app.schemas.user import LoginResponse, UserRead

# Router instance for authentication-related endpoints.
# There is no public registration: users are created by an admin via /users.
router = APIRouter()


@router.post("/login", response_model=LoginResponse)
async def login(
    request: Request, db: AsyncSession = Depends(get_db), form_data: OAuth2PasswordRequestForm = Depends()
):
    """
    Login endpoint. Expects OAuth2 password form data (username, password).
    Returns a JWT access token and the user, so the client knows the role.
    After too many failures for the name or the address the answer is 429,
    and the password is not even checked until the pause is over.
    """
    name_key = form_data.username.strip().lower()
    ip_key = request.client.host if request.client else "unknown"
    wait = rate_limit.login_by_name.hit(name_key) or rate_limit.login_by_ip.hit(ip_key)
    if wait:
        raise HTTPException(status_code=429, detail=rate_limit.TOO_MANY, headers={"Retry-After": str(wait)})

    user = await get_user_by_username(db, username=form_data.username)
    # The same answer for a wrong name, a wrong password and a deactivated
    # account, so the response does not reveal which usernames exist
    if not user or not verify_password(form_data.password, user.password_hash) or not user.is_active:
        raise HTTPException(status_code=400, detail="Incorrect username or password")

    # The right password: earlier mistakes for this name are forgiven
    rate_limit.login_by_name.reset(name_key)
    rate_limit.login_by_ip.undo(ip_key)
    access_token = create_access_token(subject=str(user.id))
    return {"access_token": access_token, "token_type": "bearer", "user": user}


@router.get("/me", response_model=UserRead)
async def me(current_user: User = Depends(get_current_user)):
    """Return the user the token belongs to."""
    return current_user
