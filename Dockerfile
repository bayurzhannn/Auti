FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 NEUROSTEP_DATA=/data LOG_DIR=/data/logs
WORKDIR /srv/neurostep
RUN groupadd -g 10001 neurostep && useradd --no-create-home --uid 10001 --gid 10001 neurostep && install -d -m 700 -o neurostep -g neurostep /data
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY *.py legal.html VERSION ./
COPY static/ static/
COPY migrations/ migrations/
COPY illustrations/ illustrations/
USER 10001:10001
EXPOSE 8560
HEALTHCHECK --interval=15s --timeout=4s --start-period=15s --retries=3 CMD ["python","-c","import os,urllib.request as u;from urllib.parse import urlsplit;r=u.Request('http://127.0.0.1:8560/health',headers={'Host':urlsplit(os.getenv('NEUROSTEP_ORIGIN','')).netloc or '127.0.0.1:8560'});u.urlopen(r,timeout=3).close()"]
CMD ["python", "-m", "uvicorn", "webapp:app", "--host", "0.0.0.0", "--port", "8560", "--workers", "1", "--no-access-log"]
