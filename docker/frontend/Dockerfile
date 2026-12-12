# Static Vue (CDN build, no npm step) served by Nginx. API paths are proxied to the API Service.
# Mainline (1.31): the stable image pins an nginx build with open CRITICAL CVEs that apk upgrade
# cannot replace (exact version pin). Upstream images also lag Alpine fixes, so upgrade at build time.
FROM nginxinc/nginx-unprivileged:1.31-alpine
USER root
RUN apk upgrade --no-cache
USER 101
ENV API_UPSTREAM=api:8000
COPY docker/frontend/default.conf.template /etc/nginx/templates/default.conf.template
COPY frontend/ /usr/share/nginx/html/
EXPOSE 8080
