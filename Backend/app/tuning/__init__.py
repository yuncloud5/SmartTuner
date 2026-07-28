"""
SmartTuner 调音分析模块
======================
将音高检测结果与目标调弦配置进行比对，
计算音分误差（cents）并输出调音状态（偏高 / 偏低 / 准确），
为前端展示和用户反馈提供结构化结果。

子模块:
- tuning_engine : 调音引擎、结果模型、调弦配置

依赖：app.music.note_converter
"""

from app.tuning.tuning_engine import (
    GUITAR_STANDARD,
    StringConfig,
    TuningEngine,
    TuningResult,
    TuningStatus,
)

__all__ = [
    "TuningStatus",
    "TuningResult",
    "StringConfig",
    "TuningEngine",
    "GUITAR_STANDARD",
]
