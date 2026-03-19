# services/teacher_client.py

import requests
import os
from fastapi import HTTPException, status
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from core.config import TEACHER_SERVICE_URL, INTERNAL_SERVICE_TOKEN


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


def get_teacher_details(teacher_id: str):
    """
    Secure call to Teacher Service.
    Validates teacher existence and status.
    Fail-fast to prevent hanging calls.
    """

    try:
        response = _session().get(
            f"{TEACHER_SERVICE_URL}/teachers/{teacher_id}",
            headers={
                "Authorization": f"Bearer {INTERNAL_SERVICE_TOKEN}",
                "X-Internal-Service": INTERNAL_SERVICE_NAME,
            },
            timeout=TIMEOUT_SECONDS
        )

        if response.status_code == 404:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Teacher not found"
            )

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Teacher service unavailable"
            )

        data = response.json()

        details = data.get("details", {})
        if details.get("status") != "ACTIVE":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Teacher is not active"
            )

        return data

    except requests.exceptions.Timeout:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Teacher service timeout"
        )

    except requests.exceptions.RequestException:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Teacher service connection error"
        )