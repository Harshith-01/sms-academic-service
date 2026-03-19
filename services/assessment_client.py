import requests
import os
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from core.config import ASSESSMENT_SERVICE_URL, INTERNAL_SERVICE_TOKEN

TIMEOUT_SECONDS = 3
INTERNAL_SERVICE_NAME = os.getenv("INTERNAL_SERVICE_NAME", "academic-service")


def _session() -> requests.Session:
    retry = Retry(
        total=2,
        connect=2,
        read=2,
        backoff_factor=0.3,
        status_forcelist=[429, 500, 502, 503, 504],
        allowed_methods=["GET", "POST"],
    )
    adapter = HTTPAdapter(max_retries=retry)
    sess = requests.Session()
    sess.mount("http://", adapter)
    sess.mount("https://", adapter)
    return sess


def is_assessment_service_ready() -> bool:
    """Check assessment service readiness safely for checkpoint endpoints."""
    if not ASSESSMENT_SERVICE_URL:
        return False

    try:
        response = _session().get(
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
