FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd -u 10001 -m runner && mkdir -p /run/bina-strategies && chown runner:runner /run/bina-strategies
WORKDIR /runner
COPY --chown=runner:runner strategy_runner/ ./
USER runner
CMD ["python", "server.py"]
