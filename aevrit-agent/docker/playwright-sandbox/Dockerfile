# Hardened least-privilege Playwright sandbox container for AEVRIT/JARVIS Job Hunter.
# Never copies .env, SQLite DB, OAuth tokens, or repository source code.
FROM mcr.microsoft.com/playwright/python:v1.50.0-noble

RUN (id -u pwuser >/dev/null 2>&1 || useradd --create-home --shell /usr/sbin/nologin --uid 10001 pwuser) \
    && mkdir -p /app /workspace \
    && chown -R pwuser:pwuser /app /workspace

WORKDIR /app
COPY --chown=pwuser:pwuser sandbox_entrypoint.py /app/sandbox_entrypoint.py

ENV PYTHONUNBUFFERED=1 \
    HOME=/tmp \
    PLAYWRIGHT_BROWSERS_PATH=/ms-playwright

USER pwuser
ENTRYPOINT ["python", "/app/sandbox_entrypoint.py"]
