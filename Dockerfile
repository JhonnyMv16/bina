FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATA_DIR=/app/data
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd -u 10001 -m robot
COPY --chown=robot:robot app ./app
COPY --chown=robot:robot tools.py ./tools.py
RUN mkdir -p /app/data /run/bina-strategies /run/bina-browser /run/bina-reference && chown robot:robot /app/data /run/bina-strategies /run/bina-browser /run/bina-reference
USER robot
EXPOSE 18080
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:18080/health',timeout=3)"
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "18080", "--workers", "1", "--no-access-log"]
