"""ML: models train, predict valid output and are repeatable.

The scores are on SYNTHETIC data, so these tests only check that the code
works. They do not (and cannot) say the models are accurate on real data.
"""
import unittest

import pandas as pd

from dialysis import ml


class Classifier(unittest.TestCase):
    def test_predicts_yes_or_no(self):
        m = ml.get_models()
        row = dict(vehicle="rickshaw", road_risk="high", phone="no", distance="far")
        self.assertIn(ml.predict_follow_up(m["classifier"], m["labels"], row), ("Yes", "No"))

    def test_obvious_synthetic_cases(self):
        m = ml.get_models()
        worst = dict(vehicle="rickshaw", road_risk="high", phone="no", distance="far")
        best = dict(vehicle="car", road_risk="low", phone="yes", distance="near")
        self.assertEqual(ml.predict_follow_up(m["classifier"], m["labels"], worst), "Yes")
        self.assertEqual(ml.predict_follow_up(m["classifier"], m["labels"], best), "No")

    def test_report_has_the_expected_keys_and_a_consistent_matrix(self):
        r = ml.get_models()["classifier_report"]
        for key in ("accuracy", "precision", "recall", "matrix", "test_rows"):
            self.assertIn(key, r)
        self.assertEqual(sum(map(sum, r["matrix"])), r["test_rows"])

    def test_label_order_is_no_then_yes(self):
        self.assertEqual(list(ml.get_models()["labels"].classes_), ["No", "Yes"])

    def test_training_is_repeatable(self):
        _, _, a = ml.train_classifier()
        _, _, b = ml.train_classifier()
        self.assertEqual(a, b)


class Regressor(unittest.TestCase):
    def test_predicts_positive_minutes_that_grow_with_distance(self):
        model = ml.get_models()["regressor"]
        rows = pd.DataFrame([dict(km=k, water_cm=10, rain_mm=20, vehicle="car")
                             for k in (2, 8, 14)])
        short, mid, long_ = model.predict(rows)
        self.assertTrue(0 < short < mid < long_)

    def test_slower_vehicle_takes_longer(self):
        model = ml.get_models()["regressor"]
        rows = pd.DataFrame([dict(km=10, water_cm=10, rain_mm=20, vehicle=v)
                             for v in ("car", "tractor")])
        car, tractor = model.predict(rows)
        self.assertLess(car, tractor)

    def test_unseen_vehicle_does_not_crash(self):
        model = ml.get_models()["regressor"]
        row = pd.DataFrame([dict(km=5, water_cm=0, rain_mm=0, vehicle="boat")])
        self.assertEqual(len(model.predict(row)), 1)

    def test_report_keys(self):
        r = ml.get_models()["regressor_report"]
        self.assertTrue({"MAE", "RMSE", "R2"} <= set(r))


if __name__ == "__main__":
    unittest.main()
