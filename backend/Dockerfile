FROM python:3.12-slim
WORKDIR /app
COPY requirements.lock.txt requirements.lock.txt
RUN pip install --no-cache-dir -r requirements.lock.txt gunicorn==23.0.0
COPY app app
COPY migrations migrations
COPY alembic.ini .
RUN useradd --create-home --uid 10001 kpa
USER kpa
EXPOSE 8000
# FORWARDED_ALLOW_IPS lists the proxy addresses trusted for X-Forwarded-For (the nginx container).
# The API port must stay on a private network; never publish it directly.
ENV FORWARDED_ALLOW_IPS="*" WEB_CONCURRENCY=2
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/ready', timeout=4)"
CMD ["sh", "-c", "exec gunicorn app.main:app --worker-class uvicorn.workers.UvicornWorker --workers ${WEB_CONCURRENCY} --bind 0.0.0.0:8000 --forwarded-allow-ips \"${FORWARDED_ALLOW_IPS}\" --timeout 120 --access-logfile -"]
