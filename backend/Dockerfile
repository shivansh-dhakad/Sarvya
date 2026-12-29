FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# OpenCV headless and torch need a small set of system libraries.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 curl \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-dev.txt ./
RUN pip install -r requirements.txt gunicorn==23.0.0

COPY . .

RUN mkdir -p /app/uploads /app/models

EXPOSE 8000

# API default. Override command for migrations or the dedicated inference worker:
#   flask --app app db upgrade
#   flask --app app inference-worker
CMD ["gunicorn", "run:app", "--bind", "0.0.0.0:8000", "--workers", "2", "--threads", "4", "--timeout", "120", "--access-logfile", "-", "--error-logfile", "-"]
