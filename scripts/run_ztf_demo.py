"""课题 6.2 真实 ZTF 样本演示：公开归档 Avro → 映射 → 阈值裁决（无标签）。

落盘 results/ztf_real_demo.json。数据性质：真实样本无标签，只做管线实证，
不报 Precision/Recall。解码缺 avro 包时走失败留痕落盘 results/ztf_attempt.json
并以退出码 2 结束（不静默假成功）。

运行（仓根目录，需带 avro 的解释器）：
隔离 venv 一次性准备：
    python3 -m venv /tmp/opencode/avro-venv && /tmp/opencode/avro-venv/bin/pip install avro
演示：
    /tmp/opencode/avro-venv/bin/python scripts/run_ztf_demo.py
默认样本来源：tests/fixtures/ 下的真实 .avro（从 ztf_public_20251201.tar.gz
流式抽取的成员，来源 URL 与 sha256 写进结果文件）。无单文件直链的定性
证据见结果文件 access_attempts（索引curl/HEAD/tar 流式抽取均实测于 2026-12-16）。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from ztf_ingest import (  # noqa: E402
    AVRO_INSTALL_HINT,
    alert_record_to_input,
    decode_avro,
    screen_real_alerts,
    sha256_file,
)

ARCHIVE_URL = "https://ztf.uw.edu/alerts/public/ztf_public_20251201.tar.gz"
ARCHIVE_BYTES = 6947114781  # HEAD 实测 Content-Length（2025-12-01 夜包，约 6.9GB）

# 本轮实测访问留痕：索引只有整夜 tar.gz、无单个 .avro 直链，单文件用流式抽取
ACCESS_ATTEMPTS = [
    {
        "attempt": "curl 索引 https://ztf.uw.edu/alerts/public/ 列目录",
        "result": "HTTP 200，索引 3127 个条目全为整夜 tar.gz（ztf_public_<date>.tar.gz）+ MD5SUMS/VALIDATE；无单个 .avro 直链、无子目录",
    },
    {
        "attempt": "HEAD 单文件直链猜测 https://ztf.uw.edu/alerts/public/ztf_public_20251201.tar.gz",
        "result": "HTTP 200 Content-Length=6947114781；索引内亦无 pub/YYYY.../ztf_*.avro 式路径，直链拼法不存在",
    },
    {
        "attempt": "流式抽取：curl 该 tar.gz | tar 头部成员抽前若干 .avro 后中止下载",
        "result": "成功：gzip 流头部即按序含 .avro 成员（每条约 63~75KB），无需下载整包；本轮完整解出 12 条，交付统计用按成员顺序前 3 条",
    },
    {
        "attempt": "解码：隔离 venv /tmp/opencode/avro-venv 的 apache-avro 1.12.2",
        "result": "成功：每文件 1 条记录，顶层字段与 candidate 子字段见 src/ztf_ingest.py 映射表",
    },
]


def _check_threshold_alignment() -> None:
    """与合成链阈值口径对齐自检：只读 screening.py 源码文本（不 import，
    隔离 venv 无 numpy 且只许装 avro），BASELINE_THRESHOLDS 数值漂移即失败。"""
    import re
    from ztf_ingest import MAG_MAX, MOTION_MAX_ARCSEC_PER_DAY
    src = (REPO_ROOT / "src" / "screening.py").read_text(encoding="utf-8")
    m_mag = re.search(r'"mag_max":\s*([\d.]+)', src)
    m_mot = re.search(r'"motion_max":\s*([\d.]+)', src)
    assert m_mag and float(m_mag.group(1)) == MAG_MAX, "mag_max 口径漂移"
    assert m_mot and float(m_mot.group(1)) == MOTION_MAX_ARCSEC_PER_DAY, "motion_max 口径漂移"


def main() -> int:
    _check_threshold_alignment()

    fixture_dir = REPO_ROOT / "tests" / "fixtures"
    samples = sorted(fixture_dir.glob("*.avro"))
    if not samples:
        attempt = {
            "status": "FAILED_NO_SAMPLES",
            "access_attempts": ACCESS_ATTEMPTS,
            "blocker": f"{fixture_dir} 下无 .avro 样本；{AVRO_INSTALL_HINT}",
        }
        (REPO_ROOT / "results" / "ztf_attempt.json").write_text(
            json.dumps(attempt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("失败留痕已落盘 results/ztf_attempt.json（无样本）")
        return 2

    sources = []
    inputs: list[dict] = []
    try:
        for p in samples:
            records = decode_avro(p)
            sources.append({
                "file": p.name,
                "source_archive_url": ARCHIVE_URL,
                "archive_content_length_bytes": ARCHIVE_BYTES,
                "member_in_archive": p.name,
                "bytes": p.stat().st_size,
                "sha256": sha256_file(p),
                "records_decoded": len(records),
            })
            for rec in records:
                inputs.append(alert_record_to_input(rec))
    except RuntimeError as e:
        attempt = {
            "status": "FAILED_DECODE",
            "access_attempts": ACCESS_ATTEMPTS,
            "blocker": str(e),
            "next_step": "在隔离 venv 安装 avro 后重跑；Fink broker API 需认证客户端、Lasair 需 token，公开归档流式抽取已可得单文件，无需认证",
        }
        (REPO_ROOT / "results" / "ztf_attempt.json").write_text(
            json.dumps(attempt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"解码失败留痕已落盘 results/ztf_attempt.json：{e}")
        return 2

    decisions, distribution = screen_real_alerts(inputs)
    result = {
        "topic": "6.2",
        "data_nature": "REAL_ZTF_PUBLIC_SAMPLE_NO_LABELS",
        "marking": "真实样本无标签，只做管线实证，不报 Precision/Recall",
        "sources": sources,
        "n_alerts": len(inputs),
        "field_mapping": "src/ztf_ingest.py 模块 docstring 映射表（color=None 单历元无颜色；motion 真实样本上 MOTION_UNAVAILABLE：prv 历史 ra/dec 实测为 null，置 None 不编造；运动维由 ssdistnr 规则承担）",
        "catalog_policy": "真实星表交叉不可得（仓内 SYNTHETIC-CATALOG 与真实坐标不可比）；以告警内嵌 distnr/magnr 近邻作 CATALOG_PROXY_FROM_ALERT 代理交叉，见 ztf_ingest docstring",
        "screening_thresholds": {"mag_max": 21.5, "motion_max_arcsec_per_day": 5.0,
                                 "rb_min": 0.5, "distnr_max_arcsec": 2.0},
        "decision_distribution": distribution,
        "decisions": decisions,
        "access_attempts": ACCESS_ATTEMPTS,
        "note": "阈值为透明过滤口径（与合成基线同数值者已断言对齐），非本仓调优；rb_min=0.5 为常规 real-bogus 过滤口径。样本取自 tar 成员顺序前 3，未按裁决结果挑选。",
    }
    out = REPO_ROOT / "results" / "ztf_real_demo.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"真实样本数: {len(inputs)}，裁决分布: {distribution}")
    for d in decisions:
        print(f"  {d['object_id']} candid={d['candid']} -> {d['decision']} {d['advisories']}")
    print(f"已落盘: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
