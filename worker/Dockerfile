# syntax=docker/dockerfile:1
FROM ghcr.io/astral-sh/uv:0.11.8 AS uv

FROM python:3.12-slim

COPY --from=uv /uv /uvx /bin/

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH="/opt/venv/bin:$PATH" \
    RENDER_FONTS_DIR=/usr/share/fonts/truetype/liberation \
    RENDER_FONT_PATH=/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf \
    STORAGE_BACKEND=auto \
    LOCAL_STORAGE_DIR=/home/worker/.worker-media

WORKDIR /app

# ffmpeg/ffprobe + fonts for motion graphics and burned-in subtitles (Phase 4).
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        ffmpeg \
        fonts-liberation \
        fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

COPY src ./src
RUN uv sync --frozen --no-dev

RUN useradd --create-home --uid 10001 worker \
    && mkdir -p /home/worker/.worker-media \
    && chown -R worker:worker /app /opt/venv /home/worker/.worker-media
USER worker

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["condend-worker", "healthcheck"]

CMD ["condend-worker", "serve"]
