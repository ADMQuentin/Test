"""Repair of almost-valid JSON from the model. Run: cd backend && python3 -m unittest tests.test_json_repair"""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.presentation.json_repair import loads  # noqa: E402

GOOD = {"client": "Delmas", "slides": [{"type": "couverture", "titre": "T", "notes": "n"}, {"type": "merci", "titre": "M", "contacts": [{"nom": "A", "role": "B"}]}]}


class Repair(unittest.TestCase):
    def check(self, text, expected=GOOD, repaired=True):
        data, was = loads(text)
        self.assertEqual(data, expected)
        self.assertEqual(was, repaired)

    def test_valid_is_untouched(self):
        self.check(json.dumps(GOOD), repaired=False)

    def test_fence_and_sentence_around(self):
        self.check("Voici le plan :\n```json\n" + json.dumps(GOOD) + "\n```\nBonne présentation !")

    def test_missing_comma_between_objects(self):
        self.check('{"client":"Delmas","slides":[{"type":"couverture","titre":"T","notes":"n"}{"type":"merci","titre":"M","contacts":[{"nom":"A","role":"B"}]}]}')

    def test_missing_comma_between_keys(self):
        self.check('{"client":"Delmas" "slides":[{"type":"couverture","titre":"T" "notes":"n"},{"type":"merci","titre":"M","contacts":[{"nom":"A","role":"B"}]}]}')

    def test_unescaped_inner_quote(self):
        data, was = loads('{"client":"Delmas","slides":[{"type":"couverture","titre":"Le "plan" cible","notes":"n"}]}')
        self.assertTrue(was)
        self.assertEqual(data["slides"][0]["titre"], 'Le "plan" cible')

    def test_extra_and_mismatched_closers(self):
        self.check('{"client":"Delmas","slides":[{"type":"couverture","titre":"T","notes":"n"},{"type":"merci","titre":"M","contacts":[{"nom":"A","role":"B"}]}]}]}')
        self.check('{"client":"Delmas","slides":[{"type":"couverture","titre":"T","notes":"n"},{"type":"merci","titre":"M","contacts":[{"nom":"A","role":"B"]}]}]}')

    def test_truncated_answer_is_closed(self):
        data, was = loads('{"client":"Delmas","slides":[{"type":"couverture","titre":"T","notes":"n"},{"type":"merci","titre":"Me')
        self.assertTrue(was)
        self.assertEqual(data["slides"][1]["titre"], "Me")
        data, _ = loads('{"client":"Delmas","slides":[{"type":"couverture","titre":"T",')
        self.assertEqual(data["slides"][0]["titre"], "T")

    def test_raw_line_break_in_string(self):
        data, _ = loads('{"client":"Delmas","slides":[{"type":"couverture","titre":"T","notes":"ligne 1\nligne 2"}]}')
        self.assertEqual(data["slides"][0]["notes"], "ligne 1 ligne 2")

    def test_numbers_and_booleans_keep_their_type(self):
        data, _ = loads('{"a":1 "b":true "c":null,"d":[1 2 3]}')
        self.assertEqual(data, {"a": 1, "b": True, "c": None, "d": [1, 2, 3]})


if __name__ == "__main__":
    unittest.main()
