FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv/store

RUN groupadd --gid 10001 store \
    && useradd --uid 10001 --gid store --no-create-home --shell /usr/sbin/nologin store \
    && install -d -o store -g store -m 0700 /srv/store/database \
    && touch /srv/store/database/.gitkeep

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY app ./app
COPY run.py ./

USER store
EXPOSE 8000
CMD ["python", "run.py"]
