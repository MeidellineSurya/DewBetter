# The public demo's app (DECISION_LOG.md D-071): the demo app and Tesseract, plus what the
# one-off setup runs: the migrations, the CosIng loader and the read-only role.
# Built from backend/ (see backend/.dockerignore), on the server, for its own processor: amd64 on
# the free Micro (D-073), arm64 on an Arm server.
FROM python:3.12-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY requirements.txt ./
RUN pip install -r requirements.txt

COPY alembic.ini ./
COPY alembic ./alembic
COPY data/cosing ./data/cosing
COPY scripts/load_ingredients.py ./scripts/
COPY app ./app

# Not root. compose.yaml also makes the filesystem read-only, with /tmp in memory.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin demo
USER demo

EXPOSE 8000
# compose.yaml gives the full command, with the address of the one proxy to trust.
CMD ["uvicorn", "app.demo.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
