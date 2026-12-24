"""The saved weights must be what the model learned, and few picks must not say much about a make."""
import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import predict
import train
from features import MAKE_COLS, build_training_pairs


class Weights(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.X, cls.y = build_training_pairs(train.load_pairs())

    def test_plain_weights_give_the_same_answer_as_the_model(self):
        pipe = train.make_pipeline(0.1).fit(self.X, self.y)
        by_hand = self.X.fillna(0) @ train.raw_weights(pipe)
        np.testing.assert_allclose(by_hand, pipe.decision_function(self.X), atol=1e-9)

    def test_a_make_with_few_picks_gets_a_small_liking(self):
        picks = (self.X[MAKE_COLS] != 0).sum()
        liking = predict.load_weights()[MAKE_COLS].abs()
        self.assertTrue((liking[picks == 0] < 1e-9).all())
        self.assertLess(liking[picks < 10].max(), 0.2)
        self.assertGreater(liking.max(), 0.2)

    def test_the_weights_set_by_hand_are_saved(self):
        saved = predict.load_weights()
        for name, weight in train.FIXED_WEIGHTS.items():
            self.assertEqual(saved[name], weight)


if __name__ == "__main__":
    unittest.main()
