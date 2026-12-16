"""课题 6.2 最小原型演示：合成告警流 → 时间切分 → 筛选双组对照 → 规划双序对照。

落盘 results/demo.json。数据性质 SYNTHETIC（见模块内 data_source_attempts），
不得冒充真实候选。运行（仓根目录）：
    python3 scripts/run_demo.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from screening import (  # noqa: E402
    CATALOG_VERSION,
    DATA_NATURE,
    LogisticScreener,
    baseline_screen,
    generate_alert_stream,
    planning_claim,
    precision_recall_f1,
    schedule_night,
    screening_claim,
    stratified_recall,
    time_split,
)

DATA_SOURCE_ATTEMPTS = [
    {
        "source": "ZTF public archive (ztf.uw.edu/alerts/public)",
        "url": "https://ztf.uw.edu/alerts/public/",
        "result": "索引可达；单夜 tar.gz 约 12.5GB(Content-Length 实测)，流式可列首批 .avro 文件名，但 Avro 解码不在标准库+numpy 约束内，且无金标准标签",
    },
    {
        "source": "ALeRCE ZTF Database API (api.alerce.online/ztf/v1/objects)",
        "url": "https://api.alerce.online/ztf/v1/objects/?limit=3",
        "result": "308 到尾斜杠后仍超时/空响应（--max-time 25 两次），限时内未取到样本",
    },
    {
        "source": "Fink broker",
        "url": "https://ztf.fink-broker.org/about",
        "result": "数据传输需 fink-client 认证（文档口径），无 token 跳过（按派单要求）",
    },
    {
        "source": "Lasair",
        "url": "https://lasair.readthedocs.io/en/main/quickstart.html",
        "result": "需 token，按派单要求跳过",
    },
    {
        "result": "降级合成告警流（SYNTHETIC），全程标注，不得冒充真实候选",
    },
]


def main() -> int:
    alerts = generate_alert_stream(seed=42, n_objects=600, n_nights=20)
    cut_night = 14
    train, test, split_info = time_split(alerts, cut_night)

    # --- 筛选验收（测试集，天体级 P/R/F1 + 分层） ---
    baseline_hits = baseline_screen(test)
    baseline_ids = {a.object_id for a in baseline_hits}
    baseline_metrics = precision_recall_f1(None, baseline_ids, test)

    clf = LogisticScreener().fit(train)
    claimed_hits = clf.screen(test)
    claimed_ids = {a.object_id for a in claimed_hits}
    claimed_metrics = precision_recall_f1(None, claimed_ids, test)

    screening = screening_claim(baseline_metrics, claimed_metrics)

    # --- 规划验收（与筛选分开）：测试集最后两夜入选候选，同预算贪心 vs 随机 ---
    budget_min = 240
    plan_pool = [a for a in claimed_hits if a.night >= 18]
    # 基线组也需概率列：基线命中者用同模型概率排序不行，故贪心用声称组概率、随机组同池对照
    greedy = schedule_night(plan_pool, budget_min=budget_min, order="greedy")
    rand_vals = []
    for s in range(20):
        r = schedule_night(plan_pool, budget_min=budget_min, order="random",
                           rng=np.random.default_rng(1000 + s))
        rand_vals.append(r["effective_per_telescope_hour"])
    random_mean = float(np.mean(rand_vals)) if rand_vals else 0.0
    planning = planning_claim(greedy, random_mean)

    result = {
        "topic": "6.2",
        "data_nature": DATA_NATURE,
        "warning": "SYNTHETIC 合成告警流，仅校准管线，不得冒充真实候选；真实分布/金标准待 Mentor 口径",
        "data_source_attempts": DATA_SOURCE_ATTEMPTS,
        "catalog_version": CATALOG_VERSION,
        "generator": {"seed": 42, "n_objects": 600, "n_nights": 20,
                      "class_mix": {"star": 0.62, "variable": 0.23, "transient": 0.07, "moving": 0.08}},
        "split": split_info,
        "screening": {
            "baseline_catalog_plus_thresholds": baseline_metrics,
            "claimed_catalog_plus_logistic": claimed_metrics,
            "baseline_stratified": stratified_recall(test, baseline_ids),
            "claimed_stratified": stratified_recall(test, claimed_ids),
            "falsification": screening,
        },
        "planning": {
            "pool": "声称组入选且 night>=18 的告警条",
            "pool_n": len(plan_pool),
            "budget_minutes_per_night": budget_min,
            "greedy": greedy,
            "random_trials_20_mean_per_hour": round(random_mean, 6),
            "falsification": planning,
        },
        "acceptance_separate": "筛选与规划分开验收：上两节分别有证伪字段",
    }

    out_path = REPO_ROOT / "results" / "demo.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"数据性质: {DATA_NATURE}（合成，不得冒充真实候选）")
    print(f"切分: train={split_info['train_n']} test={split_info['test_n']} "
          f"跨界剔除={split_info['crossing_objects_dropped_from_test']} 重叠={split_info['object_overlap']}")
    print(f"筛选基线 F1={baseline_metrics['f1']} P={baseline_metrics['precision']} R={baseline_metrics['recall']}")
    print(f"筛选声称 F1={claimed_metrics['f1']} P={claimed_metrics['precision']} R={claimed_metrics['recall']}")
    print(f"筛选证伪: {screening['verdict']}")
    print(f"规划贪心 单位机时有效={greedy['effective_per_telescope_hour']} 随机均值={random_mean:.4f} "
          f"用时={greedy['used_minutes']}/{budget_min}分")
    print(f"规划证伪: {planning['verdict']}")
    print(f"已落盘: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
