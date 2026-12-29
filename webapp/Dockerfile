# ── Stage 1: Build React frontend ────────────────────────────────────────────
# The output (dist/, version.txt) is plain static files, identical for every
# architecture, so this stage runs once on the build machine's own platform.
# Emulating it for arm64 under QEMU was slow and could crash npm ci with
# "qemu: uncaught target signal 4 (Illegal instruction)", hanging the CI build.
FROM --platform=$BUILDPLATFORM node:26.15.1-alpine AS frontend
WORKDIR /frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
# Imported as ../locales, the same place as in the repository.
COPY locales/ /locales/
RUN npm run build
# Hand the same version to the backend stage, so both report one number.
RUN node -p "require('./package.json').version" > /version.txt

# ── Stage 2: Python backend ───────────────────────────────────────────────────
# Pinned, like everything below: an unreviewed upstream update must not change
# what ships (bcrypt 5 once turned long passwords into HTTP 500s).
FROM python:3.11.18-slim
# Unbuffered, so print() diagnostics reach `docker compose logs` as they happen
# instead of sitting in a buffer until it fills or the process exits.
ENV PYTHONUNBUFFERED=1
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
# requirements-lock.txt: exact versions with hashes, generated from requirements.txt
# (see the comment there).
COPY requirements-lock.txt .
RUN pip install --no-cache-dir --require-hashes -r requirements-lock.txt
# Runs unprivileged. The entrypoint starts as root only to hand the mounted
# volumes to this user, then drops root for the app itself.
RUN groupadd --gid 1000 app && useradd --uid 1000 --gid app --no-create-home --shell /usr/sbin/nologin app
COPY --chmod=755 docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
COPY main.py i18n.py ./
COPY locales/ ./locales/
COPY --from=frontend /version.txt ./version.txt
COPY --from=frontend /frontend/dist ./static
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8080"]
