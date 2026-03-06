import requests
from fastapi import HTTPException, status

from core.config import ASSESSMENT_SERVICE_URL, INTERNAL_SERVICE_TOKEN

TIMEOUT_SECONDS = 3


def is_assessment_service_ready() -> bool:
    """Check assessment service readiness safely for checkpoint endpoints."""
    if not ASSESSMENT_SERVICE_URL:
        return False

    try:
        response = requests.get(
            f"{ASSESSMENT_SERVICE_URL}/health",
            headers={"Authorization": f"Bearer {INTERNAL_SERVICE_TOKEN}"},
            timeout=TIMEOUT_SECONDS,
        )
        return response.status_code == 200
    except requests.RequestException:
        return False
