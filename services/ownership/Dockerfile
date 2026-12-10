FROM python:3.15.2-slim-bookworm

# install the latest security updates for the base image
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt \
    && pip uninstall -y pip setuptools \
    && rm -rf /usr/local/lib/python3.15/ensurepip

COPY app ./app

USER app

EXPOSE 5001

CMD ["uvicorn", "app.main:app", \
     "--host", "0.0.0.0", "--port", "5001", \
     "--ssl-keyfile", "/certs/service.key", \
     "--ssl-certfile", "/certs/service.crt"]
