import logging

from fastapi import FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.api.articles import router as articles_router
from app.api.auth import router as auth_router
from app.api.categories import router as categories_router
from app.api.community import router as community_router
from app.api.engagements import router as engagements_router
from app.api.experts import router as experts_router
from app.api.media import router as media_router
from app.api.payments import router as payments_router
from app.core.config import settings


logger = logging.getLogger("in4.api")

app = FastAPI(
    title="IN4 API",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
    allow_origin_regex=settings.cors_origin_regex or None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next) -> Response:
    """Add browser hardening headers without changing API response bodies."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("X-Permitted-Cross-Domain-Policies", "none")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    if settings.environment.lower() == "production":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if request.url.path.startswith("/api/auth/"):
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("Pragma", "no-cache")
    return response

app.include_router(auth_router)
app.include_router(experts_router)
app.include_router(payments_router)
app.include_router(articles_router)
app.include_router(categories_router)
app.include_router(engagements_router)
app.include_router(community_router)
app.include_router(media_router)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request, exc: RequestValidationError) -> JSONResponse:
    errors: dict[str, list[str]] = {}
    for error in exc.errors():
        location = error.get("loc", ())
        field = str(location[-1]) if location else "request"
        errors.setdefault(field, []).append(error["msg"])
    return JSONResponse(
        status_code=400,
        content={"status": "error", "message": "Validation failed.", "errors": errors},
    )


@app.exception_handler(HTTPException)
async def http_error_handler(request, exc: HTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        headers=exc.headers,
        content={
            "status": "error",
            "message": str(exc.detail),
            "errors": {},
        },
    )


@app.exception_handler(Exception)
async def unexpected_error_handler(request, exc: Exception) -> JSONResponse:
    """Keep unexpected failures machine-readable without exposing internals."""
    logger.exception("Unhandled API exception: %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "status": "error",
            "message": "An unexpected server error occurred. Please try again.",
            "errors": {},
        },
    )


@app.get("/api/health/", tags=["health"])
def health_check() -> dict[str, str]:
    return {"status": "ok"}
