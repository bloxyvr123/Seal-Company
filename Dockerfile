# Runs YAACC on any host that takes a Dockerfile (Railway, Render, Fly.io, a VPS).
# Player data is only kept if the host gives it a volume: see "Other hosts" in README.md.
FROM python:3.12-slim
WORKDIR /app
COPY Backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt "gunicorn>=23,<26"
COPY Backend/ .
ENV PYTHONUNBUFFERED=1
CMD ["sh", "-c", "exec gunicorn backend:app --bind 0.0.0.0:${PORT:-8080} --workers 2 --threads 8 --preload --worker-tmp-dir /dev/shm"]
