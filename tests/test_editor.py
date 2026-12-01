"""Plan edits: prompts keep the manual changes, the slide tool schema is an object, the answer is validated (route logic is exercised in the app)."""
import json
import sys
import types
import unittest

for name, attrs in (("app.claude_examples", {"_with_identity": lambda x: x, "get_client": lambda: None}), ("app.ut_usage", {"increment_prompt": None})):
    sys.modules.setdefault(name, types.SimpleNamespace(**attrs))
try:
    import anthropic  # noqa: F401
except ImportError:
    sys.modules["anthropic"] = types.SimpleNamespace(BadRequestError=Exception)

from app.presentation import editor, plan_schema as ps  # noqa: E402

PLAN = {"client": "Delmas", "date": "2026-10-23", "slides": [
    {"type": "couverture", "titre": "Titre modifié à la main", "sous_titre": "", "notes": ""},
    {"type": "merci", "titre": "Merci", "notes": "", "contacts": []}]}


class Editor(unittest.TestCase):
    def test_schema_is_an_object_with_defs(self):
        sch = editor.slide_tool_schema()
        self.assertEqual(sch["type"], "object")
        self.assertIn("slide", sch["properties"])
        self.assertTrue(sch["$defs"])
        json.dumps(sch)

    def test_adjust_prompt_keeps_manual_edits(self):
        p = editor.adjust_prompt(PLAN, "ajoute le budget")
        self.assertIn("Titre modifié à la main", p)
        self.assertIn("CONSERVE À L'IDENTIQUE", p)
        self.assertIn("ajoute le budget", p)

    def test_slide_prompts(self):
        self.assertIn("slide n°1", editor.slide_prompt(PLAN, 0, "plus synthétique"))
        self.assertIn("insérée", editor.slide_prompt(PLAN, None, "budget"))

    def test_one_slide_validation(self):
        ok = editor._one_slide({"slide": {"type": "merci", "titre": "Merci", "contacts": []}})
        self.assertEqual(ok["type"], "merci")
        ok = editor._one_slide({"type": "couverture", "titre": "T"})
        self.assertEqual(ok["type"], "couverture")
        with self.assertRaises(Exception):
            editor._one_slide({"slide": {"type": "inconnu", "titre": "x"}})

    def test_plan_validates(self):
        self.assertEqual(len(ps.Plan.model_validate(PLAN).slides), 2)

    def test_edit_slide_retries_with_the_error(self):
        import asyncio
        calls = []

        async def fake(prompt, say, timeout, schema):
            calls.append(prompt)
            return '{"slide": {"type": "inconnu", "titre": "x"}}' if len(calls) == 1 else '{"slide": {"type": "merci", "titre": "Merci", "contacts": []}}'
        orig, editor._ask = editor._ask, fake
        try:
            out = asyncio.run(editor.edit_slide(PLAN, 1, "plus court"))
        finally:
            editor._ask = orig
        self.assertEqual(out["type"], "merci")
        self.assertEqual(len(calls), 2)
        self.assertIn("REJETÉE", calls[1])

    def test_adjust_plan(self):
        import asyncio

        async def fake(prompt, say, timeout, schema):
            return json.dumps(PLAN)
        orig, editor._ask = editor._ask, fake
        try:
            out = asyncio.run(editor.adjust_plan(PLAN, "garde tout"))
        finally:
            editor._ask = orig
        self.assertEqual(out["slides"][0]["titre"], "Titre modifié à la main")


if __name__ == "__main__":
    unittest.main()
