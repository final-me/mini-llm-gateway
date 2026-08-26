# 构建阶段：安装项目依赖
FROM python:3.12-slim AS runtime

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    GATEWAY_CONFIG=/app/config/gateway.yaml

# 系统依赖尽量精简
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY app ./app
COPY config ./config

RUN pip install --no-cache-dir .

RUN mkdir -p /app/data

EXPOSE 8000

# 测试/部署环境直接用 uvicorn，不依赖 uv
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
