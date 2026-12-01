import os
import time
import unittest

try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app import auth
except ImportError:
    TestClient = None


@unittest.skipUnless(TestClient, "fastapi test client not available here")
class Auth(unittest.TestCase):
    def setUp(self):
        os.environ.pop("APP_ACCESS_PASSWORD", None)
        auth._fails.clear()
        app = FastAPI()
        auth.install(app)

        @app.get("/api/private")
        async def private():
            return {"secret": 1}

        @app.get("/api/health")
        async def health():
            return {"ok": True}

        self.c = TestClient(app)

    def test_api_is_closed_without_session(self):
        self.assertEqual(self.c.get("/api/private").status_code, 401)
        self.assertEqual(self.c.get("/api/health").status_code, 200)
        self.assertFalse(self.c.get("/api/auth/me").json()["authenticated"])

    def test_wrong_and_right_password(self):
        for body in ({"password": "nope"}, {}, {"password": "   "}, {"password": 12}):
            r = self.c.post("/api/auth/login", json=body)
            self.assertEqual(r.status_code, 200)                      # a wrong password is not an HTTP error
            self.assertFalse(r.json()["authenticated"])
            self.assertEqual(r.json()["detail"], "Mot de passe incorrect.")
            self.assertNotIn("set-cookie", r.headers)
        self.assertEqual(self.c.get("/api/private").status_code, 401)
        r = self.c.post("/api/auth/login", json={"password": "HR-Path-@UT"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["authenticated"])
        cookie = r.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        self.assertIn("samesite=lax", cookie)
        self.assertEqual(self.c.get("/api/private").status_code, 200)
        self.assertTrue(self.c.get("/api/auth/me").json()["authenticated"])
        self.c.post("/api/auth/logout")
        self.assertEqual(self.c.get("/api/private").status_code, 401)

    def test_forged_and_expired_tokens(self):
        self.assertFalse(auth.valid_token("abc.def"))
        self.assertFalse(auth.valid_token(None))
        t = auth.make_token()
        self.assertTrue(auth.valid_token(t))
        self.assertFalse(auth.valid_token(t[:-2] + "00"))
        self.assertFalse(auth.valid_token(auth.make_token(time.time() - auth.SESSION_SECONDS - 5)))
        self.c.cookies.set(auth.COOKIE, "x.y")
        self.assertEqual(self.c.get("/api/private").status_code, 401)

    def test_brake_after_five_failures(self):
        for _ in range(5):
            self.assertFalse(self.c.post("/api/auth/login", json={"password": "bad"}).json()["authenticated"])
        r = self.c.post("/api/auth/login", json={"password": "HR-Path-@UT"}).json()
        self.assertFalse(r["authenticated"])
        self.assertIn("Trop de tentatives", r["detail"])

    def test_password_from_environment_and_no_clear_text_in_source(self):
        os.environ["APP_ACCESS_PASSWORD"] = "Autre-Secret-1"
        try:
            self.assertFalse(self.c.post("/api/auth/login", json={"password": "HR-Path-@UT"}).json()["authenticated"])
            self.assertTrue(self.c.post("/api/auth/login", json={"password": "Autre-Secret-1"}).json()["authenticated"])
        finally:
            os.environ.pop("APP_ACCESS_PASSWORD", None)
        self.assertNotIn("HR-Path-@UT", open(auth.__file__, encoding="utf-8").read())

    def test_typing_accidents_are_forgiven_but_not_case_or_symbols(self):
        for ok in ("HR-Path-@UT", "  HR-Path-@UT ", "HR-Path-@UT\u00a0", "\ufeffHR-Path-@UT", "HR-Path-@\u200bUT"):
            auth._fails.clear()
            self.assertTrue(self.c.post("/api/auth/login", json={"password": ok}).json()["authenticated"], repr(ok))
            self.c.post("/api/auth/logout")
        for bad in ("hr-path-@ut", "HR-Path-UT", "HR-Path-@UT1", "HR Path @UT"):
            self.assertFalse(self.c.post("/api/auth/login", json={"password": bad}).json()["authenticated"], repr(bad))

    def test_environment_password_is_normalised_too(self):
        os.environ["APP_ACCESS_PASSWORD"] = " Autre-Secret-1\n"
        try:
            self.assertTrue(self.c.post("/api/auth/login", json={"password": "Autre-Secret-1"}).json()["authenticated"])
        finally:
            os.environ.pop("APP_ACCESS_PASSWORD", None)

    def test_preflight_is_not_blocked(self):
        self.assertNotEqual(self.c.options("/api/private").status_code, 401)


if __name__ == "__main__":
    unittest.main()
