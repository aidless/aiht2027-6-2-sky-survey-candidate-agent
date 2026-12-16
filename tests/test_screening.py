"""6.2 screening 最小原型测试：时间切分/星表版本/预算约束/证伪标记构造例。

跑法（仓根目录）：python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "src"))

from screening import (  # noqa: E402
    CATALOG_VERSION,
    Alert,
    LogisticScreener,
    baseline_screen,
    check_catalog_version,
    generate_alert_stream,
    planning_claim,
    schedule_night,
    screening_claim,
    time_split,
)


def make_alert(oid, night, cls, mag=19.0, color=0.2, motion=0.01, in_catalog=False):
    return Alert(object_id=oid, night=night, true_class=cls, mag=mag, color=color,
                 motion=motion, in_catalog=in_catalog, catalog_version=CATALOG_VERSION,
                 rise_min=0, set_min=480)


class TestTimeSplit(unittest.TestCase):
    def test_no_object_across_split_on_generated_stream(self):
        alerts = generate_alert_stream(seed=7, n_objects=200, n_nights=20)
        train, test, info = time_split(alerts, cut_night=14)
        self.assertEqual(info["object_overlap"], 0)
        self.assertFalse({a.object_id for a in train} & {a.object_id for a in test})
        self.assertLess(info["train_max_night"], 14)
        self.assertGreaterEqual(info["test_min_night"], 14)

    def test_crossing_object_dropped_from_test(self):
        alerts = [make_alert("X1", 10, "transient"), make_alert("X1", 15, "transient"),
                  make_alert("X2", 16, "star")]
        train, test, info = time_split(alerts, cut_night=14)
        self.assertEqual(info["crossing_objects_dropped_from_test"], 1)
        self.assertEqual([a.object_id for a in test], ["X2"])
        self.assertEqual([a.object_id for a in train], ["X1"])


class TestCatalogVersion(unittest.TestCase):
    def test_wrong_version_rejected(self):
        a = make_alert("X1", 1, "star")
        a.catalog_version = "FUTURE-CATALOG-v99"
        with self.assertRaises(ValueError):
            check_catalog_version([a])

    def test_generated_alerts_carry_fixed_version(self):
        alerts = generate_alert_stream(seed=1, n_objects=20, n_nights=10)
        self.assertTrue(all(a.catalog_version == CATALOG_VERSION for a in alerts))
        check_catalog_version(alerts)  # 不抛错


class TestScreeningAndGenerator(unittest.TestCase):
    def test_generator_deterministic_and_mixed(self):
        a1 = generate_alert_stream(seed=42, n_objects=100, n_nights=20)
        a2 = generate_alert_stream(seed=42, n_objects=100, n_nights=20)
        self.assertEqual([x.to_dict() for x in a1], [x.to_dict() for x in a2])
        classes = {x.true_class for x in a1}
        self.assertTrue({"star", "variable", "transient"} <= classes)

    def test_baseline_rejects_catalogued_and_moving(self):
        alerts = [make_alert("C1", 1, "transient", in_catalog=True),
                  make_alert("M1", 1, "moving", motion=30.0),
                  make_alert("T1", 1, "transient")]
        hits = baseline_screen(alerts)
        self.assertEqual([a.object_id for a in hits], ["T1"])

    def test_logistic_runs_and_writes_prob(self):
        alerts = generate_alert_stream(seed=3, n_objects=150, n_nights=20)
        train, test, _ = time_split(alerts, cut_night=14)
        clf = LogisticScreener().fit(train)
        hits = clf.screen(test)
        self.assertTrue(all(0.0 <= a.candidate_prob <= 1.0 for a in hits))


class TestBudgetAndFalsification(unittest.TestCase):
    def test_budget_never_exceeded(self):
        alerts = generate_alert_stream(seed=5, n_objects=200, n_nights=20)
        _, test, _ = time_split(alerts, cut_night=14)
        clf = LogisticScreener().fit(generate_alert_stream(seed=5, n_objects=200, n_nights=20))
        hits = clf.screen(test)
        for order in ("greedy", "random"):
            r = schedule_night(hits, budget_min=120, order=order)
            self.assertLessEqual(r["used_minutes"], 120)
            self.assertTrue(r["budget_respected"])

    def test_falsification_marker_when_claim_does_not_beat_baseline(self):
        base = {"f1": 0.5}
        equal = screening_claim(base, {"f1": 0.5})
        self.assertFalse(equal["screening_claim_established"])
        self.assertIn("未成立", equal["verdict"])
        better = screening_claim(base, {"f1": 0.6})
        self.assertTrue(better["screening_claim_established"])
        worse_plan = planning_claim({"effective_per_telescope_hour": 1.0}, 1.0)
        self.assertFalse(worse_plan["planning_claim_established"])


if __name__ == "__main__":
    unittest.main()
