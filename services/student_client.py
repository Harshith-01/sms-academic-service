# services/student_client.py

import requests
import os
from fastapi import HTTPException, status
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from core.config import STUDENT_SERVICE_URL, INTERNAL_SERVICE_TOKEN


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


def validate_student_exists(student_id: str):
    """
    Ensure student exists before enrollment.
    """

    try:
        response = _session().get(
            f"{STUDENT_SERVICE_URL}/students/{student_id}",
            headers={
                "Authorization": f"Bearer {INTERNAL_SERVICE_TOKEN}",
                "X-Internal-Service": INTERNAL_SERVICE_NAME,
            },
            timeout=TIMEOUT_SECONDS
        )

        if response.status_code == 404:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Student not found"
            )

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Student service unavailable"
            )

        return response.json()

    except requests.exceptions.Timeout:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Student service timeout"
        )

    except requests.exceptions.RequestException:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Student service connection error"
        )


def get_section_student_count(class_id: int, section_id: int):
    """
    Retrieve number of students in a class-section.
    Used for capacity validation.
    """

    try:
        response = _session().get(
            f"{STUDENT_SERVICE_URL}/students",
            params={
                "class_id": class_id,
                "section_id": section_id
            },
            headers={
                "Authorization": f"Bearer {INTERNAL_SERVICE_TOKEN}",
                "X-Internal-Service": INTERNAL_SERVICE_NAME,
            },
            timeout=TIMEOUT_SECONDS
        )

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Student service unavailable"
            )

        students = response.json()
        if not isinstance(students, list):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Invalid response from student service"
            )
        
        return len(students)

    except requests.exceptions.Timeout:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Student service timeout"
        )

    except requests.exceptions.RequestException:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Student service connection error"
        )
    
def get_students_by_section(class_id: int, section_id: int):
    try:
        response = _session().get(
            f"{STUDENT_SERVICE_URL}/students",
            params={
                "class_id": class_id,
                "section_id": section_id
            },
            headers={
                "Authorization": f"Bearer {INTERNAL_SERVICE_TOKEN}",
                "X-Internal-Service": INTERNAL_SERVICE_NAME,
            },
            timeout=TIMEOUT_SECONDS
        )

        if response.status_code != 200:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Student service unavailable"
            )

        students = response.json()
        if not isinstance(students, list):
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Invalid response from student service"
            )
        return students

    except requests.exceptions.Timeout:
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Student service timeout"
        )

    except requests.exceptions.RequestException:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Student service connection error"
        )