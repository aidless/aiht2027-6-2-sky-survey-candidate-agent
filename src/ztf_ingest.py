"""课题 6.2 真实 ZTF 告警接入：公开归档 Avro → screening 输入结构 → 阈值裁决。

数据性质：真实 ZTF 公开告警样本（ztf.uw.edu 归档），无金标准标签。
本模块只做管线实证（解码、映射、裁决运转），禁止报告 Precision/Recall 等
精度数字。合成版在 src/screening.py（DATA_NATURE=SYNTHETIC），两条链分开，
本模块的真实样本不冒充合成真值，裁决结果不得回标到合成验收数字上。

依赖：解码需第三方包 apache-avro（pip install avro），只在 decode_avro()
内延迟导入；映射与裁决为纯标准库，可在无 avro 环境下用 dict 记录测试。

字段映射表（2025-12-01 公开包单样本实测 schema，2026-12-16 解码核验）
---------------------------------------------------------------------
Avro 顶层字段: schemavsn, publisher, objectId, candid, candidate,
                prv_candidates, fp_hists, cutoutScience, cutoutTemplate,
                cutoutDifference
candidate 子字段（实测，节选）: jd, fid, magpsf, rb, drb, sigmapsf, distnr,
                magnr, classtar, sgscore1, ssdistnr, ssmagnr, ssnamenr,
                ndethist, nbad, isdiffpos, ra, dec, fwhm, magfromlim ...
注意：任务书中写的 "sssistnr" 实测不存在于 schema；实测为 ssdistnr
（近邻小行星角距离，arcsec；-999 表示无近邻）、ssmagnr、ssnamenr。

映射（缺失一律置 None，不编造）:
  objectId                 -> object_id
  candid（顶层）            -> candid
  candidate.jd             -> jd（儒略日）；night 口径 = int(jd)（绝对日序号，
                               仅作分组/排序键，不与合成链的相对夜编号混用）
  candidate.magpsf         -> mag（历元视星等，与 screening 口径一致）
  颜色（g-r）               -> color=None。单历元告警只有单个滤光片 fid，
                               无单历元颜色；不从 prv 历史跨滤光片拼造颜色。
  角运动                   -> motion=None 或 motion_est：estimate_motion_from_prv()
                               由 prv_candidates 最近一条历史观测的 (ra, dec, jd)
                               与当前 candidate 算角距离/时间差估速率 (arcsec/day)，
                               标注 ESTIMATED_FROM_PRV。
                               实测注意：2025-12-01 包样本的 prv_candidates 中
                               ra/dec/magpsf 等大批字段为 null（仅 jd/fid 等
                               部分字段有值，2026-12-16 实测），故真实样本上
                               估计不可得，如实 MOTION_UNAVAILABLE 置 None；
                               运动维裁决改由 ssdistnr 规则承担（见原因码
                               REJECT_MOVING 的 ssdistnr 分支）。
  candidate.ndethist       -> ndethist（历史检出次数）
  candidate.rb / drb       -> rb / drb（real-bogus 分数，0~1）
  candidate.distnr/magnr   -> distnr / magnr（最近邻已知源角距离 arcsec / 星等）
  candidate.classtar       -> classtar（星像概率 0~1，仅作提示量，不单独裁决）
  candidate.ssdistnr 等    -> ssdistnr（-999 = 无小行星近邻哨兵值，如实保留）
  candidate.isdiffpos      -> isdiffpos（'t' 正差分检出；'f' 为负像类，不入选）

星表交叉口径（重要）:
  本仓 SYNTHETIC-CATALOG-v1-20261216 是合成坐标表，与真实天球坐标不可比，
  对真实样本跑它只会恒得「未命中」，冒充交叉是误导。故真实星表交叉在本仓
  不可得（无真实 Gaia/PS1 星表落盘），明示降级口径：用告警内嵌的 PS1 近邻
  交叉结果 distnr/magnr 作 catalog proxy（字段 CATALOG_PROXY_FROM_ALERT）。
  因此真实输入不构造 screening.Alert（其 catalog_version 固定门只接受
  SYNTHETIC 版本），改走 input dict + screen_real_alerts() 平行裁决链，
  阈值数值与 screening.BASELINE_THRESHOLDS 对齐（mag_max=21.5, motion_max=5.0，
  此处本地常量同值并在 run_ztf_demo.py 中与 screening 原值断言一致）。

裁决原因码（每条告警输出其一，顺序即优先级）:
  REJECT_INVALID            magpsf 缺失/非数值，或 isdiffpos != 't'
  REJECT_CATALOG_PROXY      distnr<=2.0 arcsec 且 magnr 为有效近邻星等
                            （内嵌近邻源代理交叉命中）
  REJECT_MOVING             ssdistnr 为有效值且 <30 arcsec（小行星近邻），
                            或 motion_est > 5.0 arcsec/day
  REJECT_REALBOGUS_LOW      rb < 0.5（常规 real-bogus 过滤口径，非本仓调优）
  REJECT_TOO_FAINT          magpsf > 21.5（与基线 mag_max 同口径）
  KEEP_CANDIDATE            通过以上各门，进后随候选池（无标签，不代表真候选）
附加提示码（不改变裁决）: COLOR_UNAVAILABLE / MOTION_ESTIMATED_FROM_PRV /
MOTION_UNAVAILABLE / LOW_HISTORY（ndethist<3，通过但历史检出少，后随需谨慎）。
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

AVRO_INSTALL_HINT = (
    "需要隔离环境安装 apache-avro：python3 -m venv /tmp/opencode/avro-venv && "
    "/tmp/opencode/avro-venv/bin/pip install avro（然后用该 venv 的 python 运行）"
)

# 与 screening.BASELINE_THRESHOLDS 同口径的数值（见模块 docstring 星表口径段）
MAG_MAX = 21.5
MOTION_MAX_ARCSEC_PER_DAY = 5.0
RB_MIN = 0.5
DISTNR_MAX_ARCSEC = 2.0
SSDISTNR_MAX_ARCSEC = 30.0
SENTINEL_MISSING = -999.0  # ZTF 哨兵：-999 表示无近邻


def sha256_file(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def decode_avro(path: str | Path) -> list[dict]:
    """用 apache-avro 解码单个 ZTF 告警 .avro 文件，返回记录 dict 列表。

    ZTF 公开包内每个 .avro 恰一条告警记录（实测），但实现不假设条数。
    无 avro 包时抛 RuntimeError 并给出隔离 venv 安装命令，不静默降级。
    """
    try:
        from avro.datafile import DataFileReader
        from avro.io import DatumReader
    except ImportError as e:
        raise RuntimeError(f"avro 包不可用：{e}。{AVRO_INSTALL_HINT}") from e
    records: list[dict] = []
    with open(path, "rb") as f:
        reader = DataFileReader(f, DatumReader())
        for rec in reader:
            records.append(rec)
        reader.close()
    return records


def _num(x) -> float | None:
    """把 Avro 数值字段安全转 float；非数值/缺失返回 None，不编造。"""
    if isinstance(x, bool) or x is None:
        return None
    if isinstance(x, (int, float)):
        return float(x)
    return None


def estimate_motion_from_prv(candidate: dict, prv_candidates) -> tuple[float | None, str]:
    """由最近一条 prv 历史观测估角速率 (arcsec/day)；无可用历史返回 (None, 码)。

    角距离用小角近似（目标在天赤道附近的 op 邻域内足够；大角距源会被
    高估但运动判据只看是否远超恒星速率量级，保守方向一致）。
    """
    if not isinstance(prv_candidates, list) or not prv_candidates:
        return None, "MOTION_UNAVAILABLE"
    ra_c, dec_c, jd_c = (_num(candidate.get(k)) for k in ("ra", "dec", "jd"))
    if ra_c is None or dec_c is None or jd_c is None:
        return None, "MOTION_UNAVAILABLE"
    best = None  # (|jd 差|, sep_arcsec)
    for p in prv_candidates:
        if not isinstance(p, dict):
            continue
        ra_p, dec_p, jd_p = (_num(p.get(k)) for k in ("ra", "dec", "jd"))
        if ra_p is None or dec_p is None or jd_p is None:
            continue
        dt = abs(jd_c - jd_p)
        if dt <= 0:
            continue
        dra = (ra_c - ra_p) * math.cos(math.radians(dec_c))
        ddec = dec_c - dec_p
        sep_arcsec = 3600.0 * math.hypot(dra, ddec)
        if best is None or dt < best[0]:
            best = (dt, sep_arcsec)
    if best is None:
        return None, "MOTION_UNAVAILABLE"
    dt, sep = best
    return sep / dt, "ESTIMATED_FROM_PRV"


def alert_record_to_input(record) -> dict:
    """真实 Avro 记录 dict → screening 输入结构（字段映射见模块 docstring）。"""
    if not isinstance(record, dict):
        raise TypeError(f"顶层记录应为 dict，实得 {type(record).__name__}")
    cand = record.get("candidate")
    if not isinstance(cand, dict):
        cand = {}
    jd = _num(cand.get("jd"))
    motion_est, motion_note = estimate_motion_from_prv(cand, record.get("prv_candidates"))
    ndethist = cand.get("ndethist")
    return {
        "object_id": record.get("objectId"),
        "candid": record.get("candid"),
        "jd": jd,
        "night_jd_int": int(jd) if jd is not None else None,
        "mag": _num(cand.get("magpsf")),
        "color": None,  # 单历元单滤光片，无颜色，如实置 None
        "motion": motion_est,
        "motion_note": motion_note,
        "ndethist": ndethist if isinstance(ndethist, int) else None,
        "rb": _num(cand.get("rb")),
        "drb": _num(cand.get("drb")),
        "distnr": _num(cand.get("distnr")),
        "magnr": _num(cand.get("magnr")),
        "classtar": _num(cand.get("classtar")),
        "ssdistnr": _num(cand.get("ssdistnr")),
        "ssnamenr": cand.get("ssnamenr"),
        "isdiffpos": cand.get("isdiffpos"),
        "fid": cand.get("fid"),
        "catalog_marking": "CATALOG_PROXY_FROM_ALERT（真实星表交叉不可得，见 docstring）",
    }


def screen_real_alerts(inputs: list[dict], rb_min: float = RB_MIN,
                       distnr_max: float = DISTNR_MAX_ARCSEC,
                       motion_max: float = MOTION_MAX_ARCSEC_PER_DAY,
                       mag_max: float = MAG_MAX) -> tuple[list[dict], dict]:
    """阈值裁决链（顺序即优先级，原因码见模块 docstring），返回 (裁决列表, 分布)。

    无金标准标签：输出只有裁决与原因码，禁止由此计算 Precision/Recall。
    """
    decisions: list[dict] = []
    distribution: dict[str, int] = {}
    for inp in inputs:
        advisories = ["COLOR_UNAVAILABLE"]
        if inp.get("motion") is not None:
            advisories.append("MOTION_ESTIMATED_FROM_PRV")
        else:
            advisories.append("MOTION_UNAVAILABLE")
        if isinstance(inp.get("ndethist"), int) and inp["ndethist"] < 3:
            advisories.append("LOW_HISTORY")

        mag, rb = inp.get("mag"), inp.get("rb")
        distnr, magnr = inp.get("distnr"), inp.get("magnr")
        ssd = inp.get("ssdistnr")
        motion = inp.get("motion")

        if mag is None or inp.get("isdiffpos") != "t":
            code = "REJECT_INVALID"
        elif (distnr is not None and distnr != SENTINEL_MISSING and distnr <= distnr_max
              and magnr is not None and 0.0 < magnr < 99.0):
            code = "REJECT_CATALOG_PROXY"
        elif ((ssd is not None and ssd != SENTINEL_MISSING and ssd < SSDISTNR_MAX_ARCSEC)
              or (motion is not None and motion > motion_max)):
            code = "REJECT_MOVING"
        elif rb is not None and rb < rb_min:
            code = "REJECT_REALBOGUS_LOW"
        elif mag > mag_max:
            code = "REJECT_TOO_FAINT"
        else:
            code = "KEEP_CANDIDATE"

        distribution[code] = distribution.get(code, 0) + 1
        decisions.append({
            "object_id": inp.get("object_id"),
            "candid": inp.get("candid"),
            "jd": inp.get("jd"),
            "decision": code,
            "advisories": advisories,
            "input": {k: inp.get(k) for k in
                      ("mag", "color", "motion", "ndethist", "rb", "distnr", "magnr",
                       "classtar", "ssdistnr", "isdiffpos", "catalog_marking")},
        })
    return decisions, distribution
