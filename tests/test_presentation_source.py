"""Planning input: a free prompt and/or documents, either alone is enough (route helper `_source`)."""
import asyncio
import sys
import types
import unittest

try:
    from fastapi import HTTPException
except ImportError:
    HTTPException = None

if HTTPException:
    for name, attrs in (("app.claude_examples", {"_with_identity": lambda x: x, "get_client": lambda: None}),
                        ("app.ut_usage", {"increment_prompt": None})):
        sys.modules.setdefault(name, types.SimpleNamespace(**attrs))
    try:
        import anthropic  # noqa: F401
    except ImportError:
        sys.modules["anthropic"] = types.SimpleNamespace(BadRequestError=Exception)
    from app.routes import presentation as P


class Up:
    def __init__(self, name, data):
        self.filename, self._d = name, data

    async def read(self):
        return self._d


@unittest.skipUnless(HTTPException, "fastapi not installed here")
class Source(unittest.TestCase):
    def run_(self, **kw):
        a = dict(files=[], file=None, text="", prompt="", consignes="")
        a.update(kw)
        return asyncio.run(P._source(**a))

    def test_prompt_alone(self):
        self.assertEqual(self.run_(prompt="10 slides pour la direction générale"), ("", "10 slides pour la direction générale"))

    def test_documents_alone_and_merged(self):
        r, w = self.run_(files=[Up("a.txt", b"Premier compte rendu de l atelier, assez long pour etre lu."), Up("b.md", b"Second document de l atelier, assez long pour etre lu.")])
        self.assertIn("=== Document : a.txt ===", r)
        self.assertIn("Second document", r)
        self.assertEqual(w, "")

    def test_documents_and_prompt(self):
        r, w = self.run_(files=[Up("a.txt", b"Texte du compte rendu de l atelier, assez long pour etre lu.")], prompt="insiste sur le planning")
        self.assertEqual(w, "insiste sur le planning")
        self.assertTrue(r.startswith("Texte du compte rendu"))

    def test_long_pasted_text_is_a_report(self):
        long = "Compte rendu. " * 60
        r, w = self.run_(prompt=long)
        self.assertEqual(r, long.strip())
        self.assertEqual(w, "")

    def test_nothing_is_refused(self):
        with self.assertRaises(HTTPException):
            self.run_()
        with self.assertRaises(HTTPException):
            self.run_(prompt="ok")

    def test_bad_format_names_the_file(self):
        with self.assertRaises(HTTPException) as cm:
            self.run_(files=[Up("x.exe", b"zz")])
        self.assertIn("x.exe", cm.exception.detail)


if __name__ == "__main__":
    unittest.main()
