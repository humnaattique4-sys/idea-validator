# syntax=docker/dockerfile:1
FROM node:20-alpine AS builder
WORKDIR /app
COPY services/ui/package.json ./
RUN npm install --no-audit --no-fund
COPY services/ui/ ./
RUN npm run build

FROM nginx:1.27-alpine AS runtime
COPY services/ui/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=builder /app/dist /usr/share/nginx/html
COPY services/ui/docker-entrypoint.sh /docker-entrypoint.sh
RUN sed -i 's/\r$//' /docker-entrypoint.sh \
    && chmod +x /docker-entrypoint.sh \
    && chown -R nginx:nginx /usr/share/nginx/html /var/cache/nginx /var/log/nginx /etc/nginx/conf.d \
    && touch /var/run/nginx.pid && chown nginx:nginx /var/run/nginx.pid
USER nginx
EXPOSE 8080
ENTRYPOINT ["/docker-entrypoint.sh"]
