# ---- 1) build the React app ----
FROM node:20-alpine AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ---- 2) Python API that also serves the built React app ----
FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONUNBUFFERED=1 FRONTEND_DIST=/srv/frontend_dist
COPY backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY backend/app ./app
COPY --from=web /web/dist ./frontend_dist
RUN useradd -m appuser && chown -R appuser /srv
USER appuser
EXPOSE 8000
# Render sets $PORT (default 10000); locally and in docker-compose it falls back to 8000.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
