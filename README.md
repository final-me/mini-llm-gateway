# Mini LLM Gateway

兼容 [OpenAI Chat Completions](https://platform.openai.com/docs/api-reference/chat) 的轻量 LLM 网关。

把客户端请求统一接到本服务，由网关完成鉴权、限流、模型路由、Prompt 注入、重试 / Fallback、流式 SSE、结构化输出校验，以及用量审计。上游可接 Fake（本地联调）或真实 OpenAI 兼容 API。

## Features

- OpenAI 兼容：`POST /v1/chat/completions`（非流式 / SSE 流式）
- 模型别名与白名单（客户端只请求 alias，如 `fast`）
- YAML 配置：Provider、路由、Prompt Bundle、重试、Fallback、鉴权、限流、熔断、审计
- 韧性：进程内 Rate Limit、Circuit Breaker、Retry、Fallback
- 流式规则：首个有效文本 chunk 之后禁止 Fallback
- Structured Output：`json_object` / `json_schema`（与 stream 互斥）
- Usage / Cost + SQLite 审计（不落盘完整 Prompt / API Key）
- Docker / docker-compose 一键启动

## Requirements

- Python **3.12+**
- 推荐使用 [uv](https://github.com/astral-sh/uv) 管理依赖（也可用 pip）

## Quick Start

### 1. 安装依赖

```bash
uv sync
```

Windows PowerShell 激活虚拟环境：

```powershell
.\.venv\Scripts\Activate.ps1
```

macOS / Linux：

```bash
source .venv/bin/activate
```

### 2. 启动服务

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

健康检查：

- `GET http://127.0.0.1:8000/health/live`
- `GET http://127.0.0.1:8000/health/ready`

默认鉴权已开启，本地测试 Key：

```text
Authorization: Bearer sk-test
```

> `config/gateway.yaml` 中只保存 Key 的 SHA-256，不存明文。

### 3. 发一次请求

```bash
curl.exe -s http://127.0.0.1:8000/v1/chat/completions ^
  -H "Authorization: Bearer sk-test" ^
  -H "Content-Type: application/json" ^
  -d "{\"model\":\"fast\",\"messages\":[{\"role\":\"user\",\"content\":\"Hello\"}]}"
```

macOS / Linux：

```bash
curl -s http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer sk-test" \
  -H "Content-Type: application/json" \
  -d '{"model":"fast","messages":[{"role":"user","content":"Hello"}]}'
```

### 4. 用 OpenAI SDK 调用

把 `base_url` 指到本网关即可（SDK 只负责协议，不绑定官方域名）：

```python
from openai import OpenAI

client = OpenAI(api_key="sk-test", base_url="http://127.0.0.1:8000/v1")

# 非流式
print(client.chat.completions.create(
    model="fast",
    messages=[{"role": "user", "content": "Hello"}],
))

# 流式
for chunk in client.chat.completions.create(
    model="fast",
    messages=[{"role": "user", "content": "Hello"}],
    stream=True,
):
    print(chunk)
```

## Configuration

主配置：[`config/gateway.yaml`](config/gateway.yaml)

环境变量示例见 [`.env.example`](.env.example)：

| 变量 | 说明 |
|---|---|
| `OPENAI_API_KEY` | 真实上游 API Key（仅当使用 openai provider） |
| `OPENAI_BASE_URL` | 上游 Base URL，默认 `https://api.openai.com/v1` |
| `GATEWAY_CONFIG` | 配置文件路径，默认 `config/gateway.yaml` |
| `GATEWAY_DEFAULT_PROVIDER` | 可选，覆盖默认 provider |

生成 API Key 哈希（写入 YAML 的 `auth.keys[].hash`）：

```bash
python -c "import hashlib; print(hashlib.sha256(b'your-secret-key').hexdigest())"
```

接真实上游时，在 YAML / 环境变量中配置 `openai` provider，并把模型路由切到对应 provider；本地默认走 `fake`，无需 Key。

## Docker

```bash
docker compose up --build
```

或：

```bash
docker build -t mini-llm-gateway:local .
docker run --rm -p 8000:8000 mini-llm-gateway:local
```

## Development

```bash
# 测试
uv sync --group dev
pytest

# 静态检查
ruff check app tests
ruff format --check app tests
```

## Project Layout

```text
app/
  api/          # HTTP 路由与 Schema
  gateway/      # 请求编排
  routing/      # 模型别名 / 白名单 / 路由
  prompt/       # Prompt Bundle
  structured/   # 结构化输出校验
  resilience/   # 限流 / 熔断 / 重试 / Fallback
  providers/    # Fake / OpenAI 适配
  usage/        # 用量与费用
  audit/        # SQLite 审计
  auth/         # API Key
  core/         # 配置与公共类型
config/
  gateway.yaml
tests/
```

## Limitations

- Rate Limit / Circuit Breaker 为**进程内**实现，多副本不共享状态
- 审计默认写入 `data/audit.sqlite3`，不保存 Prompt 全文 / messages / API Key 明文
- `stream=true` 与 `response_format` 不能同时使用
- 默认 `sk-test` 仅用于本地演示，**生产环境务必更换**

## License

尚未添加许可证文件。若要开源到 GitHub，请自行补充 `LICENSE`（例如 MIT / Apache-2.0）。
