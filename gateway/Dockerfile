FROM nginxinc/nginx-unprivileged:1.31.7-alpine3.24

USER root
RUN apk upgrade --no-cache
USER 101

COPY gateway.conf /etc/nginx/conf.d/default.conf

EXPOSE 8443
