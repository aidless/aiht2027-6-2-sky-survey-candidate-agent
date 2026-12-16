"""6.2 真实 ZTF 接入测试：映射/裁决（纯标准库，系统解释器必跑）+ 真样本解码。

真样本解码类需要 apache-avro：系统解释器无该包时 skip 并注明安装命令。
隔离 venv 装好后用 venv 的 python 跑同一命令即可真跑该类：
    python3 -m venv /tmp/opencode/avro-venv && /tmp/opencode/avro-venv/bin/pip install avro
    /tmp/opencode/avro-venv/bin/python -m unittest discover -s tests -v

tests/fixtures/ 下 3 个 .avro 为 2026-12-16 从 ZTF 公开归档
ztf_public_20251201.tar.gz 流式抽取的真实成员（各 <80KB），sha256 见
results/ztf_real_demo.json。
"""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from ztf_ingest import (  # noqa: E402
    AVRO_INSTALL_HINT,
    alert_record_to_input,
    decode_avro,
    estimate_motion_from_prv,
    screen_real_alerts,
)

FIXTURE = REPO_ROOT / "tests" / "fixtures" / "3256082470215015180.avro"
HAS_AVRO = importlib.util.find_spec("avro") is not None


def make_record(**cand_over):
    cand = {
        "jd": 2461010.5, "ra": 180.0, "dec": -13.0, "magpsf": 19.0, "rb": 0.9,
        "drb": 0.9, "distnr": 50.0, "magnr": -999.0, "classtar": 0.1,
        "ssdistnr": -999.0, "ssnamenr": None, "ndethist": 5, "isdiffpos": "t",
        "fid": 2,
    }
    cand.update(cand_over)
    return {
        "objectId": "ZTFxxTEST",
        "candid": 123,
        "candidate": cand,
        # 历史观测在同位置 -> motion 约 0
        "prv_candidates": [{"ra": 180.0, "dec": -13.0, "jd": 2461009.5}],
    }


class TestMappingPureStdlib(unittest.TestCase):
    def test_mapping_fields_and_none_color(self):
        inp = alert_record_to_input(make_record())
        self.assertEqual(inp["object_id"], "ZTFxxTEST")
        self.assertEqual(inp["mag"], 19.0)
        self.assertIsNone(inp["color"])  # 单历元无颜色，不编造
        self.assertEqual(inp["motion"], 0.0)
        self.assertEqual(inp["motion_note"], "ESTIMATED_FROM_PRV")
        self.assertIn("不可得", inp["catalog_marking"])

    def test_missing_fields_become_none(self):
        inp = alert_record_to_input({"objectId": "X", "candid": 1, "candidate": {}})
        self.assertIsNone(inp["mag"])
        self.assertIsNone(inp["motion"])
        self.assertEqual(inp["motion_note"], "MOTION_UNAVAILABLE")

    def test_motion_fast_from_prv(self):
        rec = make_record()
        # 历史位置偏 0.01 度=36 arcsec，1 天前 -> 36 arcsec/day
        rec["prv_candidates"] = [{"ra": 180.0, "dec": -12.99, "jd": 2461009.5}]
        motion, note = estimate_motion_from_prv(rec["candidate"], rec["prv_candidates"])
        self.assertEqual(note, "ESTIMATED_FROM_PRV")
        self.assertAlmostEqual(motion, 36.0, places=3)

    def test_bad_record_type_rejected(self):
        with self.assertRaises(TypeError):
            alert_record_to_input([("not", "a", "dict")])


class TestScreenPureStdlib(unittest.TestCase):
    def _code(self, rec):
        decisions, _ = screen_real_alerts([alert_record_to_input(rec)])
        return decisions[0]["decision"]

    def test_keep_when_clean(self):
        self.assertEqual(self._code(make_record()), "KEEP_CANDIDATE")

    def test_catalog_proxy_rejects_nearby(self):
        self.assertEqual(self._code(make_record(distnr=0.7, magnr=14.0)),
                         "REJECT_CATALOG_PROXY")

    def test_low_rb_rejected(self):
        self.assertEqual(self._code(make_record(rb=0.2)), "REJECT_REALBOGUS_LOW")

    def test_negative_isdiffpos_invalid(self):
        self.assertEqual(self._code(make_record(isdiffpos="f")), "REJECT_INVALID")

    def test_moving_and_faint(self):
        self.assertEqual(self._code(make_record(ssdistnr=5.0)), "REJECT_MOVING")
        self.assertEqual(self._code(make_record(magpsf=22.0)), "REJECT_TOO_FAINT")

    def test_priority_catalog_before_lowrb(self):
        # 同时命中近邻与低 rb 时原因码取先行者（顺序即优先级）
        self.assertEqual(self._code(make_record(distnr=0.5, magnr=13.0, rb=0.1)),
                         "REJECT_CATALOG_PROXY")


@unittest.skipUnless(HAS_AVRO, f"真样本解码需 apache-avro。安装：{AVRO_INSTALL_HINT}")
class TestRealAvroDecode(unittest.TestCase):
    def test_fixture_decodes_one_real_record(self):
        self.assertTrue(FIXTURE.exists(), f"缺 fixture: {FIXTURE}")
        records = decode_avro(FIXTURE)
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["objectId"], "ZTF20abiqolp")
        cand = rec["candidate"]
        for key in ("jd", "magpsf", "rb", "ssdistnr", "ndethist", "ra", "dec"):
            self.assertIn(key, cand)
        inp = alert_record_to_input(rec)
        self.assertEqual(inp["object_id"], "ZTF20abiqolp")
        _, dist = screen_real_alerts([inp])
        self.assertEqual(dist, {"REJECT_CATALOG_PROXY": 1})


if __name__ == "__main__":
    unittest.main()
