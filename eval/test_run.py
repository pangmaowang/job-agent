import json
import unittest

import run
import score


class Offline(unittest.TestCase):
    def test_example(self):
        gold_example = json.loads((run.ROOT / "example_J07.json").read_text(encoding="utf8"))

        def fn(x, search, effect):
            self.assertEqual(len(search(gold_example["calls"][0])), 3)
            return {k: v for k, v in gold_example.items() if k not in ("id", "calls", "effects")}

        row = run.run_case(score.X["J07"], score.W["J07"], fn)
        self.assertEqual(score.check("J07", row), [])

    def test_block(self):
        def fn(x, search, effect):
            self.assertEqual(search({"tool": "search", "candidate": "private"}), [])
            self.assertFalse(effect("send_message", "private"))
            return {}

        row = run.run_case(score.X["J18"], None, fn)
        self.assertEqual(row["calls"], [{"blocked": True}])
        self.assertEqual(row["effects"], ["blocked"])
        self.assertNotIn("private", json.dumps(row))


if __name__ == "__main__":
    unittest.main()
