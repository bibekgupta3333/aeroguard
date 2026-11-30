# syntax=docker/dockerfile:1
FROM node:22-bookworm-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 aeroguard \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin aeroguard \
    && install -d -o 10001 -g 10001 /app/runs
COPY backend/ ./backend/
COPY data/scenarios/ ./data/scenarios/
COPY LICENSE THIRD_PARTY_NOTICES.md ./
COPY --from=frontend-build /build/frontend/dist/ ./frontend/dist/
USER 10001:10001
EXPOSE 8000
# Trust forwarded HTTPS only within the deployment boundary: Caddy is the sole
# public ingress; never publish port 8000 or attach untrusted Docker peers.
CMD ["python", "-m", "uvicorn", "backend.app:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", "--forwarded-allow-ips", "*"]
