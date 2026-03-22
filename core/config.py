import os
from dotenv import load_dotenv

load_dotenv()

def get_env(name: str, required: bool = True, default=None):
    value = os.getenv(name, default)
    if required and not value:
        raise RuntimeError(f"{name} environment variable not set")
    return value


DATABASE_URL = get_env("DATABASE_URL")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

SECRET_KEY = get_env("SECRET_KEY")
ACCESS_TOKEN_EXPIRE_MINUTES = int(get_env("ACCESS_TOKEN_EXPIRE_MINUTES", required=False, default=60))

ALLOWED_ORIGINS = get_env("ALLOWED_ORIGINS", required=False, default="").split(",")
ALLOWED_HOSTS = get_env("ALLOWED_HOSTS", required=False, default="").split(",")

TEACHER_SERVICE_URL = get_env("TEACHER_SERVICE_URL")
STUDENT_SERVICE_URL = get_env("STUDENT_SERVICE_URL")
AUTH_SERVICE_URL = get_env("AUTH_SERVICE_URL")
ASSESSMENT_SERVICE_URL = get_env("ASSESSMENT_SERVICE_URL", required=False, default="")

INTERNAL_SERVICE_TOKEN = get_env("INTERNAL_SERVICE_TOKEN")