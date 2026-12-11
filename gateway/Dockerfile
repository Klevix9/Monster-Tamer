FROM nginx/nginx-unprivileged:1.31.9-trixie

USER root
RUN apt-get update \
    && apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*
USER 101

COPY gateway.conf /etc/nginx/conf.d/default.conf

EXPOSE 8443
