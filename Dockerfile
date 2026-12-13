FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 APP_HOST=0.0.0.0 APP_DATA_DIR=/app/data APP_REPORT_DIR=/app/reports
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && useradd --create-home --uid 10001 appuser \
    && mkdir -p /app/data /app/reports \
    && chown -R appuser:appuser /app
COPY --chown=appuser:appuser app.py ./
COPY --chown=appuser:appuser gym_sensor ./gym_sensor
COPY --chown=appuser:appuser web ./web
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3)"
CMD ["python", "app.py", "serve", "--host", "0.0.0.0", "--port", "8000"]
