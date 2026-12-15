"""权重配置读取与校验。

设计原因：把权重写在配置文件里，改权重不需要改代码；启动时校验总和为100且无负权重，
避免配置错误导致评分结果不可信。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "config" / "weights.json"
EXPECTED_KEYS = {"成本", "质量", "交付", "付款", "资质"}


def load_weights(path: Path | str = DEFAULT_CONFIG) -> dict[str, Any]:
    """读取并校验权重配置；不合法直接抛 ValueError。"""
    p = Path(path)
    data = json.loads(p.read_text(encoding="utf-8"))
    weights = data.get("weights") or {}
    if set(weights.keys()) != EXPECTED_KEYS:
        raise ValueError(f"权重字段不完整：期望 {sorted(EXPECTED_KEYS)}，实际 {sorted(weights.keys())}")
    if any(float(v) < 0 for v in weights.values()):
        raise ValueError("权重不允许为负数")
    total = sum(float(v) for v in weights.values())
    if abs(total - 100.0) > 1e-9:
        raise ValueError(f"权重总和必须等于100，当前为 {total}")
    return data
