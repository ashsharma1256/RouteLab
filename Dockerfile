FROM node:24-bookworm-slim AS frontend-build

WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
ENV VITE_API_URL=/

ARG VITE_MAPTILER_KEY
ENV VITE_MAPTILER_KEY=${VITE_MAPTILER_KEY}

RUN npm run build

FROM python:3.13-slim

WORKDIR /app

COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ ./backend/
COPY --from=frontend-build /app/frontend/dist ./frontend/dist

ENV PYTHONUNBUFFERED=1

EXPOSE 10000

CMD ["sh", "-c", "exec python -m uvicorn backend.hosted:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1 --no-access-log"]