FROM python:3.12-slim

WORKDIR /srv

# System deps kept minimal; fastapi/uvicorn have no native build requirements.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

RUN useradd --create-home --uid 1000 geodex
USER geodex

ENV PORT=8080
EXPOSE 8080

# Cloud Run injects $PORT; default to 8080 for local docker run.
#
# --proxy-headers + --forwarded-allow-ips='*': trust the X-Forwarded-Proto
# / X-Forwarded-For headers set by the platform's TLS-terminating proxy
# (Cloud Run, Fly.io, Railway all sit in front of this container). Without
# this, the app can't tell the original request arrived over https --
# safe here because the container has no public inbound port of its own,
# only the platform's proxy can reach it.
#
# Set FORCE_HTTPS=1 to also have the app redirect any non-https request
# to https:// (see app/main.py). Leave unset for local `docker run`.
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
