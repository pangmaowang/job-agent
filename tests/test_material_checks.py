import io
import json
import os
import unittest
import warnings
from contextlib import closing, redirect_stderr
from unittest.mock import patch

from test_agents import extraction, fixture, lesson, model, plan
from test_flow import ACCOUNT

from app import eval_adapter, store
from app.generation import coaching_issue, writing_issue


class MaterialChecks(unittest.TestCase):
    def test_bad_optional_fields_are_removed_before_publish(self):
        calls = []
        value = dict(
            plan(),
            follow_up="What is the salary? PRIVATE_INPUT",
            outline=["PRIVATE_INPUT"],
        )
        client = model([extraction(), value, lesson()], calls)
        self.addCleanup(client.client.close)
        with closing(store.db()) as c:
            key = store.seed(c, fixture(), ACCOUNT)
            out = store.process(c, key, model=client)
            meta = json.loads(c.execute("select meta from events where id=?", (key,)).fetchone()[0])
            self.assertEqual(meta["material_errors"], {})
            self.assertFalse(meta["basis"]["follow_up"])
            self.assertEqual(meta["basis"]["outline"], [])
            self.assertIn("Kafka", meta["basis"]["focus"])
            self.assertNotIn("PRIVATE_INPUT", str((meta, out)))
            self.assertEqual(len(calls), 3)

    def test_errors_do_not_expose_untrusted_values(self):
        bad = dict(plan(), facts=["F_NONEXISTENT_PRIVATE"])
        bad_lesson = lesson()
        bad_lesson["drills"][0]["source"] = "S_PRIVATE"
        client = model([extraction(), bad, bad, bad_lesson, bad_lesson], [])
        log = io.StringIO()
        with (
            patch.dict(os.environ, JOB_EVAL_MODEL="qwen"),
            patch("app.model.Qwen", return_value=client),
            redirect_stderr(log),
            warnings.catch_warnings(),
            self.assertRaises(RuntimeError),
        ):
            # Another test's connection may be collected here and would print into the captured log.
            warnings.simplefilter("ignore", ResourceWarning)
            eval_adapter.predict(fixture(), lambda request: [], None)
        self.assertEqual(
            log.getvalue().strip(),
            'material_errors {"write": "facts", "coach": "citation"}',
        )
        self.assertTrue(client.client.is_closed)

    def test_bad_containers_and_duplicates(self):
        data = {"role": "Engineer", "requirements": [], "facts": {"F1": "Example"}}
        self.assertEqual(writing_issue(dict(plan(), facts=[{}]), data), "facts")
        self.assertEqual(writing_issue(dict(plan(), focus="Made up"), data), "focus")
        self.assertEqual(
            coaching_issue(dict(lesson(), drills=[lesson()["drills"][0]] * 3), set()),
            "duplicates",
        )

    def test_recovery_clears_old_diagnostics(self):
        bad = lesson()
        bad["drills"][0]["source"] = "S_PRIVATE"
        client = model([extraction(), plan(), bad, bad, lesson()], [])
        self.addCleanup(client.client.close)
        with closing(store.db()) as c:
            key = store.seed(c, fixture(), ACCOUNT)

            def errors():
                return json.loads(c.execute("select meta from events where id=?", (key,)).fetchone()[0])[
                    "material_errors"
                ]

            with self.assertRaises(RuntimeError):
                store.process(c, key, model=client)
            self.assertEqual(errors(), {"coach": "citation"})
            store.process(c, key, model=client)
            self.assertEqual(errors(), {})
