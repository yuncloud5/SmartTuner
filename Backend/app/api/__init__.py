"""
SmartTuner API 服务模块
======================
提供 HTTP REST 接口和 WebSocket 实时调音服务。

子模块:
- routes   : REST API 路由与 Pydantic 模型
- websocket: WebSocket 实时调音端点
"""

from app.api.routes import router as rest_router
from app.api.websocket import router as ws_router

__all__ = [
    "rest_router",
    "ws_router",
]
