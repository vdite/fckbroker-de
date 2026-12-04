# fckbroker-de: standard library only, no pip install.
# Base image pinned by digest (multi-arch: amd64, arm64, …), as of 2026-11-12. Update deliberately, not automatically.
FROM python:3.13-alpine@sha256:9ef1a599f863231c3d91e941389bfdc4a2d6070557243d54df1a4e57015b960e

RUN apk add --no-cache tzdata

WORKDIR /app
COPY app/fckb /app/fckb
COPY app/data /app/data
COPY LICENSE /app/LICENSE

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    FCKB_HOST=0.0.0.0 \
    FCKB_PORT=8080 \
    FCKB_DATA=/data \
    TZ=Europe/Berlin

# Starts as root only to take ownership of /data, then drops to FCKB_UID/PUID (default 10001).
EXPOSE 8080
VOLUME ["/data"]
HEALTHCHECK --interval=60s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3)" || exit 1
CMD ["python", "-m", "fckb"]
