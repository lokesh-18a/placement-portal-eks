# Static Vue (CDN build, no npm step) served by Nginx. API paths are proxied to the API Service.
FROM nginxinc/nginx-unprivileged:1.27-alpine
ENV API_UPSTREAM=api:8000
COPY docker/frontend/default.conf.template /etc/nginx/templates/default.conf.template
COPY frontend/ /usr/share/nginx/html/
EXPOSE 8080
