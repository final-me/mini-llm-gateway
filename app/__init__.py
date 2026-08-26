"""
Mini LLM Gateway 应用包。

分层约定（禁止为省事跨层堆叠）：
- API:            app/api
- Gateway:        app/gateway
- Domain:         app/routing, prompt, structured, resilience(策略), usage
- Infrastructure: app/core, auth, streaming, health, resilience(内存实现)
- Provider:       app/providers
- Persistence:    app/audit
"""

__version__ = "0.1.0"
