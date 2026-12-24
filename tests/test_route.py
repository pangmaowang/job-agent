"""Naming the kind of an open question, and what the name leads to."""

import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from app import draft, route, store


class Fixed:
    def __init__(self, *kinds):
        self.kinds, self.asked = list(kinds), []

    def ask(self, prompt, data, valid, schema=None, name=""):
        self.asked.append(data)
        out = {"kind": self.kinds.pop(0)}
        if not valid(out):
            raise ValueError("bad")
        return out


class RouteTests(unittest.TestCase):
    def test_names(self):
        self.assertEqual(route.kind(Fixed("ties"), "Did anyone refer you?"), "personal")
        self.assertEqual(route.kind(Fixed("story"), "Tell us about a project."), "story")
        self.assertEqual(route.kind(Fixed("nonsense"), "Tell us about a project."), "unclear")

    def test_private_questions_never_reach_the_model(self):
        model = Fixed()
        for q in ("What are your salary expectations?", "Do you need visa sponsorship?", "What is your home address?"):
            self.assertEqual(route.kind(model, q), "personal")
        self.assertEqual(model.asked, [])

    def test_every_name_has_a_place(self):
        self.assertEqual(set(route.SCHEMA["properties"]["kind"]["enum"]) - set(route.TABLE), set(route.MERGE))
        both, one = {"local": 1, "large": 1}, {"local": 1}
        self.assertEqual(
            [route.suggest(k, both) for k in ("fact", "story", "personal", "")], ["local", "large", "you", "ask"]
        )
        self.assertEqual(route.suggest("story", one), "local")

    def test_tag_names_only_new_questions(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.sqlite"
            with closing(store.db(path)) as c, c:
                draft.setup(c)
                draft.add(c, "me", "j1", [{"q": "Why us?"}, {"q": "Do you know SQL?"}])
                draft.add(c, "me", "j2", [{"q": "Other job"}])
            route.tag(lambda: closing(store.db(path)), Fixed("motive", "fact"), "me", "j1")
            route.tag(lambda: closing(store.db(path)), Fixed(), "me", "j1")
            with closing(store.db(path)) as c:
                self.assertEqual([r["kind"] for r in draft.listing(c, "me", "j1")], ["motive", "fact"])
                self.assertEqual([r["kind"] for r in draft.listing(c, "me", "j2")], [""])


if __name__ == "__main__":
    unittest.main()
