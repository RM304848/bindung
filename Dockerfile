# bindung als Container fuer den Heimserver (../homeserver/docker-compose.yml).
# Offizielles schlankes Python-Image in genauer Version: fuer arm64 (Mac mini) und amd64.
FROM python:3.12.16-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Erst die Abhaengigkeiten: diese Schicht wird nur neu gebaut, wenn sich die Sperrliste aendert.
COPY requirements.lock ./
RUN pip install --no-deps -r requirements.lock

# Die gemeinsame Anmeldung (zugang), das gemeinsame Design (gefuehl) und der Web-Push (melden) als
# gebaute Pakete, genau diese Versionen; die Pruefsummen stehen in vendor/SHA256SUMS und werden hier geprueft.
COPY vendor ./vendor
RUN cd vendor && sha256sum -c SHA256SUMS && pip install --no-deps ./melden-*.whl ./zugang-*.whl ./gefuehl-*.whl

# Dann die App selbst, ohne etwas ausserhalb der Sperrliste nachzuladen.
COPY pyproject.toml LICENSE.md ./
COPY bindung ./bindung
RUN pip install --no-deps . && pip check

# Laeuft als gewoehnlicher Nutzer, nicht als root.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /daten /home/app/Downloads \
    && chown app:app /daten /home/app/Downloads
USER app

# Alle Daten (Datenbank, Push-Schluessel, Sicherungen) liegen in /daten, einem Bind-Mount.
# 0.0.0.0 im Container; compose veroeffentlicht den Port nur auf 127.0.0.1.
ENV BINDUNG_DATEN=/daten \
    BINDUNG_HOST=0.0.0.0 \
    BINDUNG_PORT=8785 \
    BINDUNG_KEINE_MENUELEISTE=1 \
    BINDUNG_KEIN_BROWSER=1

EXPOSE 8785
CMD ["bindung", "serve"]
