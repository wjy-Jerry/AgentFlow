FROM node:22-bookworm-slim AS frontend
WORKDIR /src
COPY web/package*.json ./
RUN npm ci --no-audit --no-fund
COPY web/ ./
RUN npm run build

FROM python:3.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
RUN groupadd --system agentflow && useradd --system --gid agentflow agentflow
COPY agentflow/ agentflow/
COPY --from=frontend /src/dist/ web/dist/
USER agentflow
CMD ["python", "-m", "uvicorn", "agentflow.api:app", "--host", "0.0.0.0", "--port", "8000"]
