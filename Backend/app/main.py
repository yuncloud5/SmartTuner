"""
SmartTuner FastAPI 应用入口
===========================
创建 FastAPI 应用实例，注册 REST API 和 WebSocket 路由。

启动方式（在 Backend/ 目录下）：
    uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

接口概览：
- GET  /api/tuning/health     : 健康检查
- POST /api/tuning/analyze    : 单次调音分析（JSON body）
- POST /api/chord/analyze     : 单窗 24 类和弦分析
- WS   /ws/tuner              : 实时调音 WebSocket
- WS   /ws/chord              : 逐窗和弦候选 WebSocket
"""

from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import router as rest_router
from app.api.websocket import router as ws_router
from app.api.piano import router as piano_router
from app.api.piano_websocket import router as piano_ws_router
from app.api.chord import router as chord_router
from app.api.chord_websocket import router as chord_ws_router

# ============================================================
# 日志配置
# ============================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

# ============================================================
# FastAPI 应用
# ============================================================

app = FastAPI(
    title="SmartTuner API",
    description=(
        "基于音频时序特征的智能乐器调音与和弦练习辅助系统。\n\n"
        "提供实时音高检测、音符识别、吉他调音和 24 类大/小三和弦逐窗分析。"
    ),
    version="0.1.0",
)

# CORS 中间件（允许前端跨域访问）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 注册路由
app.include_router(rest_router)
app.include_router(ws_router)
app.include_router(piano_router)
app.include_router(piano_ws_router)
app.include_router(chord_router)
app.include_router(chord_ws_router)


@app.get("/", tags=["root"])
async def root() -> dict[str, str]:
    """
    根路由：返回服务基本信息。

    Returns
    -------
    dict
        服务名称与文档链接。
    """
    return {
        "name": "SmartTuner",
        "version": "0.1.0",
        "docs": "/docs",
    }
