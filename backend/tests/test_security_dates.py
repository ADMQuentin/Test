"""Local tests for birth-date detection (numeric and French plain-word formats) and routing level.
Run: cd backend && python3 -m unittest tests.test_security_dates"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app import security as sec  # noqa: E402


def types(text: str) -> set[str]:
    return {s.type for s in sec.detect(text)}


class BirthDates(unittest.TestCase):
    def test_plain_words_all_months(self):
        months = ["janvier", "février", "fevrier", "mars", "avril", "mai", "juin", "juillet", "août", "aout",
                  "septembre", "octobre", "novembre", "décembre", "decembre", "Juin", "JUIN", "janv.", "févr.", "sept.", "déc."]
        for m in months:
            with self.subTest(month=m):
                self.assertIn("naissance", types(f"ma date de naissance est 8 {m} 1989"))

    def test_trigger_phrases(self):
        for t in ["ma date de naissance est 8 Juin 1989", "Date de naissance : 08/06/1989", "né le 8 juin 1989", "née le 12/03/1988",
                  "né en 1989-06-08", "sa date de naissance est le 1er janvier 1990", "écrire moi une lettre de demission ma date de naissance est 8 Juin 1989"]:
            with self.subTest(t=t):
                self.assertIn("naissance", types(t))

    def test_bare_plain_word_birth_date(self):
        self.assertIn("naissance", types("Julie est arrivée le 8 Juin 1989 à Lyon"))

    def test_not_birth_dates(self):
        for t in ["La date limite est le 15 mars 2026", "Réunion le 8 juin 2026", "Convention signée en 1999", "Quelle est la date de la DSN ?"]:
            with self.subTest(t=t):
                self.assertNotIn("naissance", types(t))

    def test_screenshot_case_is_sensitive_and_internal(self):
        a = sec.analyze("écrire moi une lettre de demission ma date de naissance est 8 Juin 1989")
        self.assertEqual(a.level, "sensible")
        self.assertIn("naissance", a.types)

    def test_routing_sends_sensitive_to_internal_model(self):
        from app.routes import assistant as asst
        req = asst._ALIASES["claude"]
        chosen, a, _why = asst.route_model(req, False, "écrire moi une lettre de demission ma date de naissance est 8 Juin 1989", [], [], "thomas")
        self.assertEqual(a.level, "sensible")
        self.assertEqual(chosen["id"], "understand")


if __name__ == "__main__":
    unittest.main()
