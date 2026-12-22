FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/app backend/app
COPY backend/alembic.ini backend/alembic.ini
COPY backend/migrations backend/migrations
# data/sample is always present; data/source (private pack) is included only if it exists in the build context
COPY data data
RUN useradd --create-home app && chown -R app /srv
USER app
WORKDIR /srv/backend
EXPOSE 8000
ENV LOG_FORMAT=json
# uvicorn's access log is off: it records query strings. The app logs path, status and latency per request.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --no-access-log"]
