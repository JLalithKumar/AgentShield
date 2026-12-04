from fastapi import APIRouter, Depends, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.database.session import check_database_readiness, get_db

router = APIRouter()


@router.get("/live", tags=["Health"])
def liveness_check(response: Response):
    """Lightweight process liveness probe (does not query external dependencies)."""
    response.headers["Cache-Control"] = "no-store"
    return {
        "status": "alive",
        "service": settings.PROJECT_NAME,
        "version": settings.PROJECT_VERSION,
        "environment": settings.APP_ENV,
    }


def _readiness_payload_and_response(db: Session) -> JSONResponse | dict:
    db_ok, dialect, db_state = check_database_readiness(db)
    payload = {
        "status": "healthy" if db_ok else "unhealthy",
        "readiness": "ready" if db_ok else "not_ready",
        "database": db_state,
        "dialect": dialect,
        "service": settings.PROJECT_NAME,
        "version": settings.PROJECT_VERSION,
        "environment": settings.APP_ENV,
    }
    if not db_ok:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload,
            headers={"Cache-Control": "no-store"},
        )
    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content=payload,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/health", tags=["Health"])
def health_check(db: Session = Depends(get_db)):
    """Database-aware health and readiness check (returns 503 when database is unavailable)."""
    return _readiness_payload_and_response(db)


@router.get("/ready", tags=["Health"])
def readiness_check(db: Session = Depends(get_db)):
    """Explicit readiness endpoint verifying active database connectivity."""
    return _readiness_payload_and_response(db)
