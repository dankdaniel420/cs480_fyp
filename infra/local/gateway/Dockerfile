FROM node:22-alpine AS web
WORKDIR /web
COPY apps/package*.json ./
RUN npm ci
COPY apps/ ./
RUN npm run build

FROM python:3.13-slim
WORKDIR /app
COPY services/gateway/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY services/gateway/ .
COPY --from=web /web/dist ./dist
ENTRYPOINT ["./entrypoint.sh"]
