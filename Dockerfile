# Astro Rig Monitor as a container, for a NAS (Synology, QNAP, Unraid, TrueNAS SCALE) or any
# always-on Linux box. Guide: docs/docker.md.
#
#   docker build -t astro-rig-monitor .
FROM python:3.12-slim

# tzdata: the morning report (08:00) and which night a recording belongs to follow TZ.
RUN apt-get update && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt "zeroconf>=0.130,<1"
COPY arm ./arm
COPY LICENSE THIRD-PARTY-NOTICES.md ./

# /config holds config.toml and everything the monitor writes next to it (log, nights/, reports/,
# the iPhones' registrations): relative paths in config.toml are relative to it.
# The setup page takes changes from other computers (--setup-from-lan): inside a container every
# visit comes through Docker's network. Publish the port only on your home network.
ENV PYTHONPATH=/app \
    PYTHONUNBUFFERED=1 \
    ARM_CONSOLE_LOG=1 \
    ARM_CONTAINER=1 \
    TZ=Etc/UTC
WORKDIR /config
VOLUME ["/config"]
EXPOSE 8080

HEALTHCHECK --interval=60s --timeout=5s --start-period=30s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/setup', timeout=4)"

CMD ["python", "-m", "arm", "--config", "/config/config.toml", "--setup-from-lan"]

LABEL org.opencontainers.image.title="Astro Rig Monitor" \
      org.opencontainers.image.description="Read-only guiding monitor for ASIAIR and PHD2 rigs, with alerts" \
      org.opencontainers.image.source="https://github.com/dgsgc/astro-rig-monitor" \
      org.opencontainers.image.licenses="MIT"
