FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HOME=/host-home

WORKDIR /app
COPY requirements.txt .
RUN python -m pip install --no-cache-dir --disable-pip-version-check -r requirements.txt
COPY main.py ./
COPY assets/ ./assets/
COPY docker/launch.sh ./launch.sh
COPY docker/update.sh ./update.sh
COPY docker/uninstall.sh ./uninstall.sh
RUN chmod 755 /app/*.sh && \
    useradd --uid 10001 --create-home --home-dir /home/cleaner cleaner && \
    mkdir -p /host-home && chown cleaner:cleaner /host-home

USER cleaner
ENTRYPOINT ["python", "/app/main.py"]
