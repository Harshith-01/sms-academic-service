# services/teacher_client.py

import requests
import os
from fastapi import HTTPException, status
from core.config import TEACHER_SERVICE_URL, INTERNAL_SERVICE_TOKEN


TIMEOUT_SECONDS = 3
INTERNAL_SERVICE_NAME = os.getenv("INTERNAL_SERVICE_NAME", "academic-service")


def get_teacher_details(teacher_id: str):
    """
    Secure call to Teacher Service.
    Validates teacher existence and status.
    Fail-fast to prevent hanging calls.
    """

    try:
        response = requests.get(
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