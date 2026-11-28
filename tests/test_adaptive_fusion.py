"""Standard-library smoke tests: python -m unittest discover -s tests -v"""
import math
import unittest

from research.adaptive_fusion import (FusionParams, adaptive_predict, interval,
                                      conformity_quantile, alert_use_first,
                                      use_first_priority)


class AdaptiveFusionTests(unittest.TestCase):
    def setUp(self):
        self.p = FusionParams(visual_mae=2.387, kb_sigma=2.76,
                              confidence_strength=2., disagreement_strength=1.,
                              scale_days=9.2)

    def test_weights_are_valid(self):
        for conf in [0, 0.5, 1.0]:
            v = adaptive_predict(3, 6, conf, self.p)
            self.assertGreaterEqual(v['visual_weight'], 0)
            self.assertLessEqual(v['visual_weight'], 1)
            self.assertGreaterEqual(v['days'], 3)
            self.assertLessEqual(v['days'], 6)

    def test_item_specific_uncertainty(self):
        a = adaptive_predict(3, 6, 0.95, self.p)
        b = adaptive_predict(3, 6, 0.40, self.p)
        self.assertLess(a['sigma_visual'], b['sigma_visual'])
        self.assertGreater(a['visual_weight'], b['visual_weight'])

    def test_split_conformal_group_quantile(self):
        q = conformity_quantile({str(i): i / 10 for i in range(19)}, miscoverage=.1)
        self.assertAlmostEqual(q, 1.7)

    def test_insufficient_calibration_fails_transparently(self):
        self.assertTrue(math.isinf(conformity_quantile({'a': 1.}, .1)))

    def test_lower_bound_triggers_earlier_alert(self):
        pred = adaptive_predict(3, 2.5, 0.4, self.p)
        lo, hi = interval(pred, q=1.0)
        self.assertLessEqual(lo, hi)
        self.assertEqual(alert_use_first(lo), lo <= 1)

    def test_priority_uses_lower_bound(self):
        self.assertGreater(use_first_priority(0.5, 0.8), use_first_priority(4, 0.8))


if __name__ == '__main__':
    unittest.main()
