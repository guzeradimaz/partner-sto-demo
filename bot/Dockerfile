FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY partner_bot ./partner_bot
COPY config.json .
ENV DB_PATH=/app/state/partner.db HTTP_HOST=0.0.0.0 HTTP_PORT=8814
RUN useradd -m bot && mkdir -p /app/state && chown bot /app/state
USER bot
EXPOSE 8814
CMD ["python", "-m", "partner_bot.main"]
