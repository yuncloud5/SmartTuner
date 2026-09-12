"""Reproducible offline evaluation contracts for SmartTuner recognizers."""

from app.evaluation.manifest import MANIFEST_SCHEMA_VERSION
from app.evaluation.runner import evaluate_manifest

__all__ = ["MANIFEST_SCHEMA_VERSION", "evaluate_manifest"]
