# Mini LLM Gateway

兼容 [OpenAI Chat Completions](https://platform.openai.com/docs/api-reference/chat) 的轻量 LLM 网关。

客户端统一调用 `POST /v1/chat/completions`；网关按 `model` 路由到不同上游协议适配器，屏蔽鉴权、请求体与返回格式差异。

训练目标双模型映射（本地默认 Fake，可切 DeepSeek 真上游）：

| 客户端 model | 上游协议 | Provider type |
|---|---|---|
| `deepseek-v4-pro` | OpenAI **Responses** API | `openai_responses` |
| `deepseek-v4-flash` | Anthropic **Messages** API | `anthropic_messages` |

## Features

- 统一抽象：Adapter + 按 model 动态路由
- OpenAI 兼容入口：`POST /v1/chat/completions`（非流式 / SSE）
- 流式输出：`stream=true`，SSE 逐块返回
- 结构化输出：`response_format`（`json_object` / `json_schema`；与 stream 互斥）
- 提示词版本管理：`prompt_ref`（如 `summarize@v2`）+ `prompt_variables`（`{{var}}`）
- 可观测：Token 分类（prompt/completion/total）+ `latency_ms` / `ttft_ms`（SQLite 审计）
- 韧性：统一错误码、指数退避重试（最多 3 次）、**按模型独立限流**（超限 429）
- Docker / docker-compose 一键启动

## Requirements

- Python **3.12+**
- 推荐 [uv](https://github.com/astral-sh/uv)

## Quick Start

### 1. 安装依赖

```bash
uv sync
```

Windows PowerShell：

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

默认鉴权 Key：

```text
Authorization: Bearer sk-test
```

### 3. curl 示例

双模型（本地 Fake 协议路由）：

```bash
curl -s http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer sk-test" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v4-pro","messages":[{"role":"user","content":"Hello"}]}'

curl -s http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer sk-test" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v4-flash","messages":[{"role":"user","content":"Hello"}]}'
```

流式：

```bash
curl -N http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer sk-test" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v4-pro","messages":[{"role":"user","content":"Hi"}],"stream":true}'
```

结构化输出：

```bash
curl -s http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer sk-test" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v4-flash","messages":[{"role":"user","content":"ping"}],"response_format":{"type":"json_object"}}'
```

提示词版本引用：

```bash
curl -s http://127.0.0.1:8000/v1/chat/completions \
  -H "Authorization: Bearer sk-test" \
  -H "Content-Type: application/json" \
  -d '{"model":"deepseek-v4-pro","prompt_ref":"summarize@v2","prompt_variables":{"lang":"zh","text":"hello world"}}'
```

Windows `curl.exe` 注意转义 JSON 引号，或把 body 放到文件里用 `-d @body.json`。

### 4. 验收脚本（六大功能）

```bash
uv sync --group dev
uv run python scripts/verify_acceptance.py
```

覆盖：双模型、流式、结构化、模板引用、审计可观测、重试、按模型 429。

### 5. OpenAI SDK

```python
from openai import OpenAI

client = OpenAI(api_key="sk-test", base_url="http://127.0.0.1:8000/v1")
print(client.chat.completions.create(
    model="deepseek-v4-pro",
    messages=[{"role": "user", "content": "Hello"}],
))
```

## DeepSeek 真上游

1. 在 `.env` 设置 `DEEPSEEK_API_KEY=...`
2. 修改 [`config/gateway.yaml`](config/gateway.yaml)：

```yaml
models:
  deepseek-v4-pro:
    provider: deepseek_responses   # openai_responses → /v1/responses
  deepseek-v4-flash:
    provider: deepseek_anthropic   # anthropic_messages → /v1/messages
```

对应 base_url：

- Responses：`https://api.deepseek.com`
- Anthropic：`https://api.deepseek.com/anthropic`

## Configuration

主配置：[`config/gateway.yaml`](config/gateway.yaml)  
环境变量：[`.env.example`](.env.example)

| 变量 | 说明 |
|---|---|
| `DEEPSEEK_API_KEY` | DeepSeek API Key（Responses / Anthropic 共用） |
| `DEEPSEEK_BASE_URL` | Responses base，默认 `https://api.deepseek.com` |
| `DEEPSEEK_ANTHROPIC_BASE_URL` | Anthropic base，默认 `https://api.deepseek.com/anthropic` |
| `OPENAI_API_KEY` | 旧版 Chat Completions provider |
| `GATEWAY_CONFIG` | 配置路径，默认 `config/gateway.yaml` |

生成 API Key 哈希：

```bash
python -c "import hashlib; print(hashlib.sha256(b'your-secret-key').hexdigest())"
```

## Docker

```bash
docker compose up --build
```

## Development

```bash
uv sync --group dev
pytest
ruff check app tests
ruff format --check app tests
```

## Project Layout

更细的分层、时序图、双协议对照、错误码与 FAQ：见 [`ARCHITECTURE.md`](ARCHITECTURE.md)。

```text
app/
  api/                 # HTTP 路由与 Schema
  gateway/             # 请求编排
  routing/             # 模型别名 / 白名单 / 路由
  prompt/              # Bundle + 版本化模板
  structured/          # 结构化输出校验
  resilience/          # 限流 / 熔断 / 重试 / Fallback
  providers/
    openai/            # Chat Completions
    openai_responses/  # Responses API
    anthropic/         # Messages API
    fake/              # 本地 Fake
  usage/ audit/ auth/ core/
config/gateway.yaml
scripts/verify_acceptance.py
tests/
```

## Limitations

- Rate Limit / Circuit Breaker 为进程内实现，多副本不共享
- 审计写入 `data/audit.sqlite3`，不保存 Prompt 全文 / API Key
- `stream=true` 与 `response_format` 不能同时使用
- 默认 `sk-test` 仅用于本地演示

## License

尚未添加许可证文件。
