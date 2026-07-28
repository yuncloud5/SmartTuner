"""
REST API 路由模块
=================
提供 SmartTuner 的 HTTP REST 接口，用于单次音频分析和调音结果查询。

接口：
- POST /api/tuning/analyze : 接收 PCM 音频数据，返回调音分析结果

依赖：FastAPI, Pydantic, numpy
"""

from __future__ import annotations

from typing import Optional

import numpy as np
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.realtime.tuner import RealTimeTuner
from app.tuning.tuning_engine import TuningEngine

# ============================================================
# Pydantic 响应模型
# ============================================================


class TuningResponse(BaseModel):
    """
    调音分析结果的 API 响应模型。

    Attributes
    ----------
    frequency : float
        检测到的基频频率（Hz）。
    note : str
        最近音符名称，如 "A4"、"E2"。
    target_note : str
        目标弦的音符名称。
    target_frequency : float
        目标弦的标准频率（Hz）。
    cents_error : float
        音分偏差，正值偏高，负值偏低。
    status : str
        调音状态：IN_TUNE / SHARP / FLAT。
    string_index : int or None
        匹配的弦编号（1-based），无匹配时为 null。
    midi_note : int
        最近音符的 MIDI 编号。
    """

    frequency: float = Field(..., description="检测到的基频频率（Hz）")
    note: str = Field(..., description="最近音符名称")
    target_note: str = Field(..., description="目标弦的音符名称")
    target_frequency: float = Field(..., description="目标弦的标准频率（Hz）")
    cents_error: float = Field(..., description="音分偏差（cents）")
    status: str = Field(..., description="调音状态: IN_TUNE / SHARP / FLAT")
    string_index: Optional[int] = Field(
        None, description="匹配的弦编号（1-based）"
    )
    midi_note: int = Field(..., description="最近音符的 MIDI 编号")


class AnalyzeRequest(BaseModel):
    """
    调音分析请求体。

    Attributes
    ----------
    audio : list[float]
        PCM 音频采样值列表（float32，范围建议 [-1.0, 1.0]）。
    sample_rate : int
        音频采样率（Hz），默认 16000。
    """

    audio: list[float] = Field(
        ...,
        description="PCM 音频采样值列表",
        min_length=1,
    )
    sample_rate: int = Field(
        default=16000,
        gt=0,
        description="音频采样率（Hz）",
    )
    target_notes: Optional[list[str]] = Field(
        default=None,
        description="可选的有序目标音符列表，例如 [\"E4\", \"B3\", ..., \"E2\"]",
    )


class HealthResponse(BaseModel):
    """健康检查响应。"""

    status: str = "ok"
    version: str = "0.1.0"


# ============================================================
# Router
# ============================================================

router = APIRouter(prefix="/api/tuning", tags=["tuning"])

# 模块级共享调音器（延迟初始化）
_tuner_cache: dict[int, RealTimeTuner] = {}


def _get_tuner(
    sample_rate: int,
    target_notes: Optional[list[str]] = None,
) -> RealTimeTuner:
    """
    获取指定采样率的 RealTimeTuner 实例（缓存复用）。

    Parameters
    ----------
    sample_rate : int
        音频采样率（Hz）。

    Returns
    -------
    RealTimeTuner
        对应采样率的调音控制器实例。
    """
    if target_notes is not None:
        engine = TuningEngine.from_note_names(target_notes)
        return RealTimeTuner(sample_rate=sample_rate, tuning_engine=engine)

    if sample_rate not in _tuner_cache:
        _tuner_cache[sample_rate] = RealTimeTuner(sample_rate=sample_rate)
    return _tuner_cache[sample_rate]


# ---------- 路由 ----------


@router.get("/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    """
    健康检查接口。

    Returns
    -------
    HealthResponse
        服务状态信息。
    """
    return HealthResponse(status="ok", version="0.1.0")


@router.post(
    "/analyze",
    response_model=TuningResponse,
    status_code=status.HTTP_200_OK,
    summary="分析音频数据并返回调音结果",
)
async def analyze_audio(request: AnalyzeRequest) -> TuningResponse:
    """
    接收 PCM 音频数据，执行完整的调音分析流水线，返回 JSON 结果。

    处理流程：
    1. 将请求中的 float 列表转为 numpy float32 数组
    2. 调用 RealTimeTuner.process() 执行分析
    3. 若检测到静音（process 返回 None），返回 422 错误

    Parameters
    ----------
    request : AnalyzeRequest
        包含音频数据和采样率的请求体。

    Returns
    -------
    TuningResponse
        调音分析结果。

    Raises
    ------
    HTTPException (422)
        当检测到静音或音频数据无效时返回。
    HTTPException (500)
        当分析过程出现未预期异常时返回。
    """
    try:
        audio = np.array(request.audio, dtype=np.float32)
    except (ValueError, TypeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"音频数据格式无效: {exc}",
        ) from exc

    if audio.size == 0:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="音频数据为空",
        )

    try:
        tuner = _get_tuner(request.sample_rate, request.target_notes)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"目标调弦配置无效: {exc}",
        ) from exc

    try:
        result = tuner.process(audio)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"音频分析失败: {exc}",
        ) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"分析过程出现内部错误: {exc}",
        ) from exc

    if result is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="未检测到有效音高（静音或信号过弱）",
        )

    # 获取音符信息（用于补充 note 和 midi_note 字段）
    from app.music.note_converter import frequency_to_note

    note_info = frequency_to_note(result.frequency)

    return TuningResponse(
        frequency=result.frequency,
        note=note_info.note_name,
        target_note=result.target_note,
        target_frequency=result.target_frequency,
        cents_error=result.cents_error,
        status=result.status.value,
        string_index=result.string_index,
        midi_note=note_info.midi_note,
    )
