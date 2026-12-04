# IQUP web / web_replica / admin — бір image, әртүрлі команда
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STATIC_DIR=/srv/static \
    MEDIA_DIR=/srv/media

WORKDIR /srv/app
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
 && useradd --create-home --uid 10001 iqup \
 && mkdir -p /srv/media && chown iqup:iqup /srv/media

COPY app/ /srv/app/
COPY static/ /srv/static/

USER iqup
EXPOSE 5000
# әдепкі: пайдаланушы сайты; admin сервисі compose.yml-де өз командасын береді
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "3", "--access-logfile", "-", "wsgi_user:app"]
