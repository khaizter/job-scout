import os

_DEFAULT_TEST_DATABASE_URL = "postgresql+psycopg://job_scout:job_scout@localhost:{port}/job_scout"

os.environ.setdefault(
    "TEST_DATABASE_URL",
    _DEFAULT_TEST_DATABASE_URL.format(port=os.environ.get("DB_PORT", "5432")),
)
