from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from slowapi.middleware import SlowAPIMiddleware
from slowapi.errors import RateLimitExceeded
from starlette.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from core.config import ALLOWED_ORIGINS, ALLOWED_HOSTS
from core.rate_limit import limiter
from api.routes import router
from core.db_errors import db_integrity_http_exception
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from fastapi.responses import Response
app = FastAPI(title="Academic Service")
class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        return response
app.state.limiter = limiter
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(SecurityHeadersMiddleware)

@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc):
    return JSONResponse(
        status_code=429,
        content={"detail": "Too many requests. Please try again later."}
    )


@app.exception_handler(IntegrityError)
async def integrity_error_handler(request: Request, exc: IntegrityError):
    parsed = db_integrity_http_exception(exc)
    return JSONResponse(status_code=parsed.status_code, content={"detail": parsed.detail})


# Strict CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS if ALLOWED_ORIGINS[0] else [],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Internal-Service"]
)

# Trusted hosts (NO wildcard in production)
app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=ALLOWED_HOSTS if ALLOWED_HOSTS[0] else ["localhost"]
)

app.include_router(router)


@app.get("/health")
@limiter.limit("30/minute")
def health_check(request: Request):
    return {"status": "ok"}

@app.get("/ready")
def readiness_check():
    return {"status": "ready"}
@app.middleware("http")
async def limit_body_size(request: Request, call_next):
    if request.headers.get("content-length"):
        if int(request.headers["content-length"]) > 2_000_000:
            return JSONResponse(status_code=413, content={"detail": "Payload too large"})
    return await call_next(request)