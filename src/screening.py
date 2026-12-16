"""课题 6.2 最小原型：巡天候选体筛选 + 后随观测规划仿真（双验收）。

数据性质：SYNTHETIC（合成告警流）。真实公开样本取数尝试见
scripts/run_demo.py 的 data_source_attempts；因真实流无金标准标签且
Avro 解码超出「标准库+numpy」约束，本原型用可控合成流校准管线，
产出的候选不得冒充真实候选。

依赖：仅标准库 + numpy。星表版本固定为 CATALOG_VERSION，交叉匹配
必须使用该版本（用未来编目回标过去会泄漏，故版本不符直接抛错）。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

CATALOG_VERSION = "SYNTHETIC-CATALOG-v1-20261216"
DATA_NATURE = "SYNTHETIC"

# 合成类混合比例（恒星/变源/暂现源/运动源污染）
CLASS_MIX = {"star": 0.62, "variable": 0.23, "transient": 0.07, "moving": 0.08}
TRUE_CLASSES = ("star", "variable", "transient", "moving")


@dataclass
class Alert:
    object_id: str
    night: int  # 相对夜编号（0 起），时间切分用
    true_class: str  # star/variable/transient/moving（合成真值）
    mag: float  # 视星等（越小越亮）
    color: float  # g-r 颜色指数（越小越蓝）
    motion: float  # 角运动 arcsec/day
    in_catalog: bool  # 是否命中已知源星表（固定版本）
    catalog_version: str
    rise_min: int  # 当夜升起时刻（夜开始起分钟）
    set_min: int  # 当夜落下时刻
    candidate_prob: float = 0.0  # 筛选模型输出（规划优先级来源）

    @property
    def is_candidate(self) -> bool:
        return self.true_class == "transient"

    def to_dict(self) -> dict:
        return {
            "object_id": self.object_id,
            "night": self.night,
            "true_class": self.true_class,
            "mag": round(self.mag, 4),
            "color": round(self.color, 4),
            "motion": round(self.motion, 4),
            "in_catalog": self.in_catalog,
            "catalog_version": self.catalog_version,
            "rise_min": self.rise_min,
            "set_min": self.set_min,
            "candidate_prob": round(self.candidate_prob, 6),
        }


def generate_alert_stream(seed: int = 42, n_objects: int = 600, n_nights: int = 20) -> list[Alert]:
    """生成醒目标注 SYNTHETIC 的告警流。

    每类特征分布（显式声明，非真实巡天分布）：
    - star（恒星）: mag~N(17,1.5)，color~N(0.8,0.4)，motion~|N(0,0.02)|，90% 在星表
    - variable（变源）: mag~N(17.5,1.2)，color~N(0.5,0.3)，motion 低，55% 在星表
      （未编目变源是主要假阳来源）
    - transient（暂现源=目标候选）: mag~N(19,1.0) 偏暗，color~N(0.2,0.3) 偏蓝，
      motion~|N(0,0.02)|，98% 不在星表
    - moving（运动源污染）: motion~N(25,8) arcsec/day 高角运动，其余混合
    每天体在起始夜连续出现 3-9 夜（多条告警），rise/set 为当夜可见窗。
    """
    rng = np.random.default_rng(seed)
    classes = list(CLASS_MIX.keys())
    probs = np.array([CLASS_MIX[c] for c in classes])
    probs = probs / probs.sum()
    alerts: list[Alert] = []
    for i in range(n_objects):
        cls = str(rng.choice(classes, p=probs))
        start_night = int(rng.integers(0, max(1, n_nights - 4)))
        span = int(rng.integers(3, 10))
        base_mag = float(rng.normal(17.0, 1.5))
        if cls == "star":
            mag_mu, mag_sd, col_mu, col_sd = 17.0, 1.5, 0.8, 0.4
            motion_mu, motion_sd, p_cat = 0.0, 0.02, 0.90
        elif cls == "variable":
            mag_mu, mag_sd, col_mu, col_sd = 17.5, 1.2, 0.5, 0.3
            motion_mu, motion_sd, p_cat = 0.0, 0.02, 0.55
        elif cls == "transient":
            mag_mu, mag_sd, col_mu, col_sd = 19.0, 1.0, 0.2, 0.3
            motion_mu, motion_sd, p_cat = 0.0, 0.02, 0.02
        else:  # moving
            mag_mu, mag_sd, col_mu, col_sd = 18.0, 1.2, 0.6, 0.3
            motion_mu, motion_sd, p_cat = 25.0, 8.0, 0.05
        in_catalog = bool(rng.random() < p_cat)
        color0 = float(rng.normal(col_mu, col_sd))
        for night in range(start_night, min(n_nights, start_night + span)):
            mag = base_mag + float(rng.normal(mag_mu - 17.0 if cls != "star" else 0.0, mag_sd * 0.15))
            motion = abs(float(rng.normal(motion_mu, motion_sd)))
            rise = int(rng.integers(0, 180))
            set_min = int(min(480, rise + rng.integers(240, 481)))
            alerts.append(Alert(
                object_id=f"SYN-{cls[:2].upper()}-{i:05d}",
                night=int(night),
                true_class=cls,
                mag=float(mag),
                color=color0 + float(rng.normal(0.0, 0.05)),
                motion=motion,
                in_catalog=in_catalog,
                catalog_version=CATALOG_VERSION,
                rise_min=rise,
                set_min=set_min,
            ))
    alerts.sort(key=lambda a: (a.night, a.object_id))
    return alerts


def check_catalog_version(alerts: list[Alert], version: str = CATALOG_VERSION) -> None:
    """星表版本固定门：任一告警的 catalog_version 与固定版本不符即抛错。"""
    if version != CATALOG_VERSION:
        raise ValueError(f"星表版本必须固定为 {CATALOG_VERSION}，收到 {version}")
    bad = [a.object_id for a in alerts if a.catalog_version != CATALOG_VERSION]
    if bad:
        raise ValueError(f"{len(bad)} 条告警星表版本与固定版本 {CATALOG_VERSION} 不符, 例: {bad[:3]}")


def time_split(alerts: list[Alert], cut_night: int) -> tuple[list[Alert], list[Alert], dict]:
    """按时间切分：night<cut 为训练集，night>=cut 为测试集。

    同一天体不跨集：跨界天体从测试集剔除并计数（断言两集 object_id 不交）。
    """
    check_catalog_version(alerts)
    train = [a for a in alerts if a.night < cut_night]
    test_all = [a for a in alerts if a.night >= cut_night]
    train_ids = {a.object_id for a in train}
    crossing = {a.object_id for a in test_all} & train_ids
    test = [a for a in test_all if a.object_id not in crossing]
    assert not ({a.object_id for a in train} & {a.object_id for a in test}), "同一天体跨集泄漏"
    info = {
        "cut_night": cut_night,
        "train_n": len(train),
        "test_n": len(test),
        "crossing_objects_dropped_from_test": len(crossing),
        "train_max_night": max((a.night for a in train), default=None),
        "test_min_night": min((a.night for a in test), default=None),
        "object_overlap": 0,
    }
    return train, test, info


def catalog_hard_filter(alerts: list[Alert]) -> list[Alert]:
    """星表交叉硬过滤：命中已知源星表（固定版本）直接剔除。"""
    check_catalog_version(alerts)
    return [a for a in alerts if not a.in_catalog]


# ---------- 基线：星表交叉 + 亮度/颜色/运动阈值 ----------
BASELINE_THRESHOLDS = {"mag_max": 21.5, "color_max": 1.0, "motion_max": 5.0}


def baseline_screen(alerts: list[Alert], thresholds: dict | None = None) -> list[Alert]:
    th = dict(BASELINE_THRESHOLDS)
    if thresholds:
        th.update(thresholds)
    kept = catalog_hard_filter(alerts)
    return [a for a in kept if a.mag <= th["mag_max"] and a.color <= th["color_max"] and a.motion <= th["motion_max"]]


# ---------- 简单分类器：逻辑回归（标准库+numpy 手写梯度下降，不依赖 sklearn） ----------
FEATURE_NAMES = ("mag", "color", "log_motion")


def _features(alerts: list[Alert]) -> np.ndarray:
    return np.array([[a.mag, a.color, math.log1p(a.motion)] for a in alerts], dtype=float)


class LogisticScreener:
    def __init__(self, epochs: int = 300, lr: float = 0.1, l2: float = 1e-3):
        self.epochs, self.lr, self.l2 = epochs, lr, l2
        self.mean_: np.ndarray | None = None
        self.std_: np.ndarray | None = None
        self.w_: np.ndarray | None = None
        self.b_: float = 0.0

    def fit(self, alerts: list[Alert]) -> "LogisticScreener":
        kept = catalog_hard_filter(alerts)
        X = _features(kept)
        y = np.array([1.0 if a.is_candidate else 0.0 for a in kept])
        self.mean_ = X.mean(axis=0)
        self.std_ = X.std(axis=0)
        self.std_[self.std_ == 0] = 1.0
        Xn = (X - self.mean_) / self.std_
        w = np.zeros(X.shape[1])
        b = 0.0
        n = max(1, len(y))
        for _ in range(self.epochs):
            z = Xn @ w + b
            p = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
            err = p - y
            grad_w = Xn.T @ err / n + self.l2 * w
            grad_b = float(err.mean())
            w -= self.lr * grad_w
            b -= self.lr * grad_b
        self.w_, self.b_ = w, b
        return self

    def predict_prob(self, alerts: list[Alert]) -> np.ndarray:
        assert self.w_ is not None and self.mean_ is not None
        X = _features(alerts)
        Xn = (X - self.mean_) / self.std_
        z = Xn @ self.w_ + self.b_
        return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))

    def screen(self, alerts: list[Alert], threshold: float = 0.5) -> list[Alert]:
        """星表硬过滤后逻辑回归筛选；同时把概率写回 candidate_prob 供规划排序。"""
        kept = catalog_hard_filter(alerts)
        probs = self.predict_prob(kept)
        out = []
        for a, p in zip(kept, probs):
            a.candidate_prob = float(p)
            if p >= threshold:
                out.append(a)
        return out


def precision_recall_f1(y_true: list[bool], y_pred_ids: set[str], all_alerts: list[Alert]) -> dict:
    """按告警条计 P/R/F1（y_pred_ids 为预测候选的 object_id 集合，多条告警同 object 视为预测）。

    注意口径：预测以天体为单位、真值以告警条计天体候选——这里统一到天体级：
    真值天体 = 出现过的 transient 天体；预测天体 = 入选告警的天体集合。
    """
    true_pos_objs = {a.object_id for a in all_alerts if a.is_candidate}
    pred_objs = set(y_pred_ids)
    tp = len(true_pos_objs & pred_objs)
    fp = len(pred_objs - true_pos_objs)
    fn = len(true_pos_objs - pred_objs)
    precision = tp / (tp + fp) if (tp + fp) else 0.0
    recall = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
    return {
        "tp_objects": tp, "fp_objects": fp, "fn_objects": fn,
        "true_candidate_objects": len(true_pos_objs), "pred_objects": len(pred_objs),
        "precision": round(precision, 6), "recall": round(recall, 6), "f1": round(f1, 6),
    }


def stratified_recall(all_alerts: list[Alert], pred_ids: set[str]) -> dict:
    """分层报告：每类天体「被预测为候选」的比例。

    transient 行即候选召回；其余三类行即误筛率（罕见类不被多数类淹没）。
    """
    out = {}
    for cls in TRUE_CLASSES:
        objs = {a.object_id for a in all_alerts if a.true_class == cls}
        hit = objs & set(pred_ids)
        out[cls] = {
            "objects": len(objs),
            "predicted_candidate": len(hit),
            "rate": round(len(hit) / len(objs), 6) if objs else 0.0,
        }
    return out


def screening_claim(baseline: dict, claimed: dict) -> dict:
    """证伪判据：声称组 F1 必须严格大于「星表+阈值」基线，否则筛选声称未成立。"""
    established = claimed["f1"] > baseline["f1"]
    return {
        "baseline_f1": baseline["f1"],
        "claimed_f1": claimed["f1"],
        "screening_claim_established": bool(established),
        "verdict": "成立" if established else "筛选声称未成立（不赢星表+阈值基线）",
    }


# ---------- 后随观测规划仿真（与筛选分开验收） ----------
def exposure_minutes(alert: Alert) -> int:
    """曝光需求（仿真参数，显式声明）：基线 15 分钟，越暗越久，上限 90 分钟。待 Mentor 真实口径。"""
    base = 15.0 + max(0.0, alert.mag - 17.0) * 15.0
    return int(min(90, max(10, round(base))))


def schedule_night(candidates: list[Alert], budget_min: int, night_len_min: int = 480,
                   order: str = "greedy", rng: np.random.Generator | None = None) -> dict:
    """单夜单望远镜顺序调度仿真。

    - greedy: 按 candidate_prob 降序（概率并列按曝光短者优先，省机时）
    - random: 随机序（对照基线）
    约束：总机时 <= budget_min；每条观测须落在 [rise_min, set_min] 且夜长内，
    顺序执行不重叠（时钟从 0 起，等待升起视为闲置不耗预算、但占时钟）。
    指标：单位机时有效候选数 = 排入的真候选数 / 已用机时（小时）。
    """
    if order == "greedy":
        ordered = sorted(candidates, key=lambda a: (-a.candidate_prob, exposure_minutes(a)))
    elif order == "random":
        rng = rng or np.random.default_rng(0)
        idx = rng.permutation(len(candidates)) if candidates else []
        ordered = [candidates[i] for i in idx]
    else:
        raise ValueError(f"未知排序方式: {order}")
    clock = 0
    used = 0
    scheduled: list[Alert] = []
    for a in ordered:
        exp = exposure_minutes(a)
        if used + exp > budget_min:
            continue
        start = max(clock, a.rise_min)
        if start + exp > min(a.set_min, night_len_min):
            continue
        scheduled.append(a)
        used += exp
        clock = start + exp
    tp = sum(1 for a in scheduled if a.is_candidate)
    return {
        "order": order,
        "scheduled_objects": [a.object_id for a in scheduled],
        "scheduled_n": len(scheduled),
        "effective_true_candidates": tp,
        "used_minutes": used,
        "budget_minutes": budget_min,
        "budget_respected": used <= budget_min,
        "effective_per_telescope_hour": round(tp / (used / 60.0), 6) if used else 0.0,
    }


def planning_claim(greedy: dict, random_mean_per_hour: float) -> dict:
    """证伪判据：贪心单位机时有效候选数必须大于随机基线均值，否则规划收益声称未成立。"""
    established = greedy["effective_per_telescope_hour"] > random_mean_per_hour
    return {
        "greedy_per_hour": greedy["effective_per_telescope_hour"],
        "random_mean_per_hour": round(random_mean_per_hour, 6),
        "planning_claim_established": bool(established),
        "verdict": "成立" if established else "规划收益声称未成立（不赢随机排序基线）",
    }
