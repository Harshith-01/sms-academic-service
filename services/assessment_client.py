import requests
import os
from fastapi import HTTPException, status

from core.config import ASSESSMENT_SERVICE_URL, INTERNAL_SERVICE_TOKEN

TIMEOUT_SECONDS = 3
INTERNAL_SERVICE_NAME = os.getenv("INTERNAL_SERVICE_NAME", "academic-service")


def is_assessment_service_ready() -> bool:
    """Check assessment service readiness safely for checkpoint endpoints."""
    if not ASSESSMENT_SERVICE_URL:
        return False

    try:
        response = requests.get(
            f"{ASSESSMENT_SERVICE_URL}/health",
            headers={
                "Authorization": f"Bearer {INTERNAL_SERVICE_TOKEN}",
                "X-Internal-Service": INTERNAL_SERVICE_NAME,
            },
            timeout=TIMEOUT_SECONDS,
        )
        return response.status_code == 200
    except requests.RequestException:
        return False
