"""Generation with progress per slide (SSE), stored presentations, downloads."""
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

for name, attrs in (("app.claude_examples", {"_with_identity": lambda x: x, "get_client": lambda: None}), ("app.ut_usage", {"increment_prompt": None})):
    sys.modules.setdefault(name, types.SimpleNamespace(**attrs))
try:
    import anthropic  # noqa: F401
except ImportError:
    sys.modules["anthropic"] = types.SimpleNamespace(BadRequestError=Exception)

try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.presentation import store
    from app.routes import presentation as P
    from tests import test_delmas_recette as T
except ImportError:
    TestClient = None

try:
    import fitz  # noqa: F401
except ImportError:
    fitz = None


import copy  # noqa: E402

PLAN = None
if TestClient:
    PLAN = copy.deepcopy(T.PLAN)
    PLAN["slides"][0]["titre"] = "Restitution de l'atelier Recruiting"          # the schema accepts 60 characters at most
    PLAN["slides"][0]["sous_titre"] = "Groupe Delmas : restitution de l'atelier de cadrage Recruiting, France et Espagne"


def events(resp):
    out = []
    for line in resp.iter_lines():
        if line.startswith("data:"):
            out.append(json.loads(line[5:]))
    return out


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = store.ROOT
        store.ROOT = Path(self.tmp.name)
        P.PACE = 0
        app = FastAPI(); app.include_router(P.router)
        self.c = TestClient(app)

    def tearDown(self):
        store.ROOT = self.old
        self.tmp.cleanup()

    def run_gen(self, plan=None):
        with self.c.stream("POST", "/api/presentation/generate-stream", json={"plan": plan or PLAN, "template": "hrpath", "profile": "thomas"}) as r:
            self.assertEqual(r.status_code, 200)
            return events(r)


@unittest.skipUnless(TestClient, "fastapi test client not available here")
class Generate(Base):
    def test_progress_per_slide(self):
        ev = self.run_gen()
        self.assertEqual(ev[0]["type"], "start")
        self.assertEqual(ev[0]["total"], len(PLAN["slides"]))
        slides = [e for e in ev if e["type"] == "slide"]
        self.assertEqual([e["index"] for e in slides], list(range(len(PLAN["slides"]))))
        self.assertTrue(all(e["models"] and e["models"][0]["items"] for e in slides))
        done = ev[-1]
        self.assertEqual(done["type"], "done")
        self.assertEqual(done["slides"], len(PLAN["slides"]))
        self.assertEqual(ev.index(done), len(ev) - 1)                    # progress first, then done

    def test_download_duplicate_and_expiry(self):
        pid = self.run_gen()[-1]["id"]
        r = self.c.get(f"/api/presentation/{pid}/file")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content[:2] == b"PK")
        self.assertIn(".pptx", r.headers["content-disposition"])
        d = self.c.post(f"/api/presentation/{pid}/duplicate").json()
        self.assertNotEqual(d["id"], pid)
        self.assertEqual(self.c.get(f"/api/presentation/{d['id']}/file").status_code, 200)
        self.assertEqual(self.c.get("/api/presentation/zzzzzzzzzzzz/file").status_code, 404)
        self.assertEqual(self.c.get("/api/presentation/..%2F..%2Fx/file").status_code, 404)
        import os, time
        old = time.time() - 31 * 86400
        for f in (Path(store.ROOT) / pid).iterdir():
            os.utime(f, (old, old))
        os.utime(Path(store.ROOT) / pid, (old, old))
        self.assertEqual(store.purge(), 1)
        self.assertEqual(self.c.get(f"/api/presentation/{pid}/file").status_code, 404)

    def test_invalid_plan_is_refused(self):
        r = self.c.post("/api/presentation/generate-stream", json={"plan": {"client": "x", "slides": []}})
        self.assertEqual(r.status_code, 422)

    @unittest.skipUnless(fitz, "PyMuPDF not installed here")
    def test_pdf_preview(self):
        pid = self.run_gen()[-1]["id"]
        r = self.c.get(f"/api/presentation/{pid}/pdf")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.content[:5], b"%PDF-")
        self.assertIn(r.headers["x-pdf-mode"], ("office", "apercu"))


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(TestClient, "fastapi test client not available here")
class Edit(Base):
    """Edits of a stored presentation: one slide, a global instruction (SSE), undo, history of presentations."""

    def make(self):
        done = self.run_gen()[-1]
        return done["id"], done

    def test_update_one_slide_with_content(self):
        pid, done = self.make()
        slide = copy.deepcopy(done["plan"]["slides"][2])
        slide["titre"] = "Points ouverts à trancher"
        r = self.c.post(f"/api/presentation/{pid}/slides/2", json={"op": "update", "content": slide})
        self.assertEqual(r.status_code, 200, r.text)
        j = r.json()
        self.assertEqual(j["changed"], [2])
        self.assertEqual(j["plan"]["slides"][2]["titre"], "Points ouverts à trancher")
        self.assertEqual(len(j["groups"]), len(done["plan"]["slides"]))
        self.assertTrue(any("Points ouverts" in m["title"] for g in j["groups"] for m in g))
        self.assertEqual(len(j["history"]), 1)
        self.assertIn("modifiée", j["history"][0]["label"])

    def test_invalid_content_names_the_slide_and_changes_nothing(self):
        pid, done = self.make()
        slide = copy.deepcopy(done["plan"]["slides"][2])
        slide["titre"] = "x" * 80
        r = self.c.post(f"/api/presentation/{pid}/slides/2", json={"content": slide})
        self.assertEqual(r.status_code, 422)
        self.assertIn("Slide 3", r.json()["detail"])
        self.assertEqual(self.c.get(f"/api/presentation/item/{pid}").json()["history"], [])

    def test_regenerate_with_instruction_calls_the_model_for_that_slide_only(self):
        pid, done = self.make()
        calls = []

        async def fake(plan, index, instruction, emit=None):
            calls.append((index, instruction))
            return {**plan["slides"][index], "titre": "Plus synthétique"}
        old, P.editor.edit_slide = P.editor.edit_slide, fake
        try:
            j = self.c.post(f"/api/presentation/{pid}/slides/1", json={"instruction": "plus synthétique"}).json()
        finally:
            P.editor.edit_slide = old
        self.assertEqual(calls, [(1, "plus synthétique")])
        self.assertEqual(j["plan"]["slides"][1]["titre"], "Plus synthétique")
        self.assertEqual(j["changed"], [1])

    def test_delete_and_undo(self):
        pid, done = self.make()
        n = len(done["plan"]["slides"])
        j = self.c.post(f"/api/presentation/{pid}/slides/1", json={"op": "delete"}).json()
        self.assertEqual(len(j["plan"]["slides"]), n - 1)
        u = self.c.post(f"/api/presentation/{pid}/undo").json()
        self.assertEqual(len(u["plan"]["slides"]), n)
        self.assertEqual(u["plan"]["slides"][1]["titre"], done["plan"]["slides"][1]["titre"])
        self.assertEqual(u["history"], [])
        self.assertEqual(self.c.post(f"/api/presentation/{pid}/undo").status_code, 409)
        self.assertEqual(self.c.get(f"/api/presentation/{pid}/file").status_code, 200)

    def test_adjust_streams_changed_slides_only(self):
        pid, done = self.make()
        plan = copy.deepcopy(done["plan"])
        new = {"type": "merci", "titre": "Budget", "notes": "", "contacts": []}
        plan["slides"].insert(len(plan["slides"]) - 1, new)

        async def fake(p, instruction, emit=None):
            return plan
        old, P.editor.adjust_plan = P.editor.adjust_plan, fake
        try:
            with self.c.stream("POST", f"/api/presentation/{pid}/adjust", json={"instruction": "ajoute une slide budget"}) as r:
                ev = events(r)
        finally:
            P.editor.adjust_plan = old
        self.assertEqual(ev[0]["type"], "plan")
        self.assertEqual(ev[0]["changed"], [len(plan["slides"]) - 2])              # only the new slide is grey
        slides = [e for e in ev if e["type"] == "slide"]
        self.assertEqual([e["index"] for e in slides], ev[0]["changed"])
        self.assertEqual(ev[-1]["type"], "done")
        st = ev[-1]["state"]
        self.assertEqual(len(st["plan"]["slides"]), len(plan["slides"]))
        self.assertIn("budget", st["history"][-1]["label"])

    def test_list_open_delete(self):
        pid, done = self.make()
        items = self.c.get("/api/presentation/list").json()["items"]
        self.assertEqual([i["id"] for i in items], [pid])
        self.assertTrue(items[0]["cover"]["items"])
        self.assertEqual(items[0]["slides"], len(done["plan"]["slides"]))
        o = self.c.get(f"/api/presentation/item/{pid}").json()
        self.assertEqual(len(o["groups"]), len(done["plan"]["slides"]))
        self.assertEqual(self.c.delete(f"/api/presentation/item/{pid}").status_code, 200)
        self.assertEqual(self.c.get("/api/presentation/list").json()["items"], [])
        self.assertEqual(self.c.get(f"/api/presentation/item/{pid}").status_code, 404)

