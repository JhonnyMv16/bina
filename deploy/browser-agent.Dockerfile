FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PLAYWRIGHT_BROWSERS_PATH=/opt/chromium BROWSER_PROFILE_DIR=/profiles XDG_CACHE_HOME=/tmp/.cache XDG_CONFIG_HOME=/tmp/.config
WORKDIR /browser
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 ca-certificates && pip install --no-cache-dir fastapi==0.141.1 uvicorn==0.52.1 httpx==0.28.1 playwright==1.65.3 websockets==16.0 && playwright install --with-deps chromium && rm -rf /var/lib/apt/lists/* && useradd -u 10001 -m browser
COPY browser_agent /browser/browser_agent
RUN mkdir -p /profiles /run/bina-browser && chown -R browser:browser /profiles /run/bina-browser /opt/chromium
USER browser
CMD ["python", "-m", "browser_agent.start"]
