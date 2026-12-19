FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    XY_DATA_DIR=/data \
    XY_HOST=0.0.0.0 \
    XY_PORT=8000 \
    XY_OPEN_BROWSER=0 \
    TZ=Asia/Shanghai

WORKDIR /app

# 时区数据 + 健康检查所需的最小依赖（curl 仅用于手工排查，可保留）
RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY static ./static
COPY browser-extension ./browser-extension
COPY run.py ./

RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin radar \
    && mkdir -p /data \
    && chown -R radar:radar /data /app

USER radar

VOLUME ["/data"]
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).status == 200 else 1)"

ENTRYPOINT ["python", "run.py", "--no-browser"]
