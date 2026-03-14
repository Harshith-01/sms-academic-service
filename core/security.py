from jose import jwt, JWTError
from fastapi import HTTPException, status, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from core.config import SECRET_KEY

ALGORITHM = "HS256"

security = HTTPBearer(auto_error=True)

ROLE_ALIASES = {
    "SUPER_ADMIN": "SUPERADMIN",
    "ACADEMIC_COORDINATOR": "COORDINATOR",
}


def _normalize_role(role: str | None) -> str:
    if not role:
        return ""
    return ROLE_ALIASES.get(role, role)


def _has_required_role(actual_role: str, allowed_roles: list[str]) -> bool:
    actual = _normalize_role(actual_role)
    allowed = {_normalize_role(item) for item in allowed_roles}

    if actual in {"SUPERADMIN", "SUPERADMIN1"}:
        return True

    if "ADMIN" in allowed and actual in {"ADMIN", "SUPERADMIN", "SUPERADMIN1"}:
        return True

    if "COORDINATOR" in allowed and actual in {"COORDINATOR", "ADMIN", "SUPERADMIN", "SUPERADMIN1"}:
        return True

    return actual in allowed


def verify_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    token = credentials.credentials

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("sub")
        role = payload.get("role")

        if not user_id or not role:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token payload"
            )

        return {
            "user_id": user_id,
            "role": role,
            "claims": payload,
        }

    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token"
        )


def require_role(allowed_roles: list[str]):
    def role_checker(user=Depends(verify_token)):
        if not _has_required_role(user.get("role", ""), allowed_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied"
            )
        return user
    return role_checker