# The SlipReady email assistant: a background worker with no web address. It needs nothing but Python's standard library.
FROM python:3.14-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 TZ=UTC DATA_DIR=/data LOGS_DIR=/data/logs QUIET_STARTUP=yes
COPY app ./app
COPY checklists ./checklists
COPY deploy/start.sh ./start.sh
CMD ["sh", "/app/start.sh"]
