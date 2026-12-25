"""The saved weights must be what the model learned, few picks must not say much about a make, and the
public game must not be able to take over the model."""
import json
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import predict
import train
from features import MAKE_COLS, build_training_pairs
from prepare_data import count_picks, load_game_totals


class Weights(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.X, cls.y = build_training_pairs(train.load_pairs())

    def test_plain_weights_give_the_same_answer_as_the_model(self):
        pipe = train.make_pipeline(0.1).fit(self.X, self.y)
        by_hand = self.X.fillna(0) @ train.raw_weights(pipe)
        np.testing.assert_allclose(by_hand, pipe.decision_function(self.X), atol=1e-9)

    def test_a_make_with_few_picks_gets_a_small_liking(self):
        picks = (self.X[MAKE_COLS] != 0).sum() + (train.load_game().X[MAKE_COLS] != 0).sum()
        liking = predict.load_weights()[MAKE_COLS].abs()
        self.assertTrue((liking[picks == 0] < 1e-9).all())
        self.assertLess(liking[picks < 10].max(), 0.2)
        self.assertGreater(liking.max(), 0.2)

    def test_the_weights_set_by_hand_are_saved(self):
        saved = predict.load_weights()
        for name, weight in train.FIXED_WEIGHTS.items():
            self.assertEqual(saved[name], weight)

    def test_the_saved_model_knows_the_latest_picks_from_the_game(self):
        model = json.loads(predict.MODEL_PATH.read_text())
        self.assertEqual(model["game_picks_tested"], count_picks(load_game_totals()))
        self.assertIn(model["game_picks_used"], [0, model["game_picks_tested"]])


class PublicGame(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        merged = train.load_pairs()
        cls.X, cls.y = build_training_pairs(merged)
        cls.buyers = merged["buyer_id"]
        cls.pairs = merged[["buyer_id", "car_a", "car_b"]].drop_duplicates().reset_index(drop=True)

    def game(self, a_picks, b_picks, pairs=300):
        """As if this many people had chosen each car, for pairs that the experts judged too."""
        return train.load_game(self.pairs.head(pairs).assign(a_picks=a_picks, b_picks=b_picks))

    def test_one_pair_counts_as_12_picks_at_most(self):
        for a_picks, b_picks, counts in [(3, 1, 4), (12, 0, 12), (300, 100, 12)]:
            game = self.game(a_picks, b_picks, pairs=1)
            self.assertAlmostEqual(game.weight.sum(), counts)
            self.assertAlmostEqual(game.weight[game.y == 1].sum() / counts, a_picks / (a_picks + b_picks))

    def test_the_whole_game_counts_as_a_quarter_of_the_experts_at_most(self):
        self.assertAlmostEqual(self.game(1, 0, pairs=10).limited_weight(1000).sum(), 10)
        self.assertAlmostEqual(self.game(5000, 0).limited_weight(1000).sum(), 250)

    def test_without_the_game_it_is_a_plain_fit(self):
        plain = train.raw_weights(train.make_pipeline(0.1).fit(self.X, self.y))
        ours = train.raw_weights(train.fit(0.1, self.X, self.y, train.no_game(self.X)))
        np.testing.assert_allclose(ours, plain, atol=1e-9)

    def test_a_buyer_who_is_held_out_is_left_out_of_the_game_too(self):
        game = self.game(1, 1)
        rest = game.without(["b01", "b02"])
        self.assertFalse(rest.buyers.isin(["b01", "b02"]).any())
        self.assertEqual(len(rest.X), len(rest.y))
        self.assertEqual(len(rest.X), (~game.buyers.isin(["b01", "b02"])).sum())

    def test_a_flood_of_wrong_picks_cannot_turn_the_model_around(self):
        """Bots who always choose the car that the experts turned down, 5,000 times for each pair."""
        opposite = 1 - train.load_pairs().loc[self.pairs.index, "a_won"]
        game = self.game(opposite * 5000, (1 - opposite) * 5000, pairs=len(self.pairs))
        weights = train.raw_weights(train.fit(0.1, self.X, self.y, game))
        right = ((self.X.fillna(0) @ weights > 0) == self.y).mean()
        self.assertGreater(right, 0.7)

    def test_picks_that_make_it_clearly_worse_are_not_used(self):
        self.assertTrue(train.game_helps(0.493, 0.491))
        self.assertTrue(train.game_helps(0.493, 0.497))         # a tie, see SAME_LOSS
        self.assertFalse(train.game_helps(0.493, 0.51))

    def test_no_file_yet_is_no_picks(self):
        empty = pd.DataFrame(columns=["buyer_id", "car_a", "car_b", "a_picks", "b_picks"])
        self.assertEqual(count_picks(empty), 0)
        self.assertEqual(len(train.load_game(empty).y), 0)


if __name__ == "__main__":
    unittest.main()
