# The frontend: only static files (HTML, CSS, JS), served by nginx running as an unprivileged user.
# It is NOT part of the backend docker compose network. It only calls the HTTPS gateway
# from the browser (https://localhost:8443).
FROM nginxinc/nginx-unprivileged:1.31.7-alpine3.24

USER root
RUN apk upgrade --no-cache
USER 101

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY index.html style.css /usr/share/nginx/html/
COPY js /usr/share/nginx/html/js

# the gateway only accepts calls from the origin http://localhost:5173
EXPOSE 5173
