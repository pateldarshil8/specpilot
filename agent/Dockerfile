# SpecPilot: API, dashboard and Chromium in one image.
#   docker build -t specpilot .
#   docker run --rm -p 8000:8000 --env-file .env -v specpilot-data:/data specpilot
FROM node:22-slim AS dashboard
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
WORKDIR /app
COPY pyproject.toml ./
COPY specpilot ./specpilot
RUN pip install . && playwright install --with-deps chromium \
    && chmod -R a+rX /ms-playwright
COPY --from=dashboard /web/dist ./web/dist

RUN useradd --create-home specpilot && mkdir /data && chown specpilot /data
USER specpilot
# Chromium runs inside this container, which is the sandbox; the user namespace sandbox
# is unavailable under Docker's default profile.
ENV SPECPILOT_DATA_DIR=/data \
    SPECPILOT_WEB_HOST=0.0.0.0 \
    SPECPILOT_WEB_DIST_DIR=/app/web/dist \
    SPECPILOT_BROWSER_ARGS=--no-sandbox,--disable-dev-shm-usage
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"
CMD ["specpilot", "serve"]
