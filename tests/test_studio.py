import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import providers
import server

class ProvidersTest(unittest.TestCase):
    def test_openrouter_quota_not_confused_with_money(self):
        def fake(url,key,provider):
            if url.endswith("/key"):
                return {"data":{"free_model_daily_requests":{"limit":50,"used":12,"remaining":38},"limit":100,"limit_remaining":90,"usage_monthly":10,"expires_at":"2027-01-01"}},{}
            return {"data":[{"id":"a:free"},{"id":"a","pricing":{"prompt":"0.001"}}]},{}
        r=providers.probe("openrouter","fake-key",fake)
        self.assertEqual(r["status"],"authenticated")
        self.assertEqual(r["quota"]["daily_remaining"],38)
        self.assertEqual(r["quota"]["key_spending_remaining_usd"],90)
        self.assertEqual(r["models"][0]["free"],"listed_free")
        self.assertEqual(r["models"][1]["free"],"listed_paid")

    def test_unknown_does_not_invent_quota(self):
        r=providers.probe("nvidia","fake-key",lambda *a:({"data":[{"id":"nvidia/example"}]},{}))
        self.assertEqual(r["quota"],{})
        self.assertEqual(r["status"],"catalog_only")

    def test_groq_headers(self):
        r=providers.probe("groq","fake",lambda *a:({"data":[{"id":"example"}]},{"x-ratelimit-remaining-requests":"12","x-ratelimit-limit-requests":"1000"}))
        self.assertEqual(r["quota"]["daily_remaining"],12)

    def test_manual(self):
        r=providers.probe("devin","",lambda *a:self.fail("network"))
        self.assertEqual(r["metadata_calls"],0)

    def test_error_no_generation(self):
        def fake(*args): raise providers.ProviderError("rate_limited","HTTP 429")
        r=providers.probe("gemini","fake",fake)
        self.assertEqual(r["status"],"rate_limited")
        self.assertEqual(r["models"],[])

class StorageTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.db=patch.object(server,"DB",Path(self.temp.name)/"test.db")
        self.db.start()
        self.crypto=patch.multiple(server,seal=lambda s:("TEST:"+s).encode(),unseal=lambda b:b.decode()[5:])
        self.crypto.start()
        server.init()
    def tearDown(self):
        self.crypto.stop()
        self.db.stop()
        self.temp.cleanup()
    def test_create_update_delete_no_secret_response(self):
        kid=server.save({"provider":"groq","label":"Test","secret":"fake-secret","daily_limit":100})
        self.assertNotIn("fake-secret",json.dumps(server.state()))
        server.save({"id":kid,"provider":"groq","label":"Test 2","secret":""})
        self.assertTrue(server.state()["credentials"][0]["has_secret"])
        with self.assertRaises(ValueError): server.save({"provider":"groq","label":"Duplicate","secret":"fake-secret"})
        server.remove(kid)
        self.assertEqual(server.state()["credentials"],[])
    def test_manual_and_validation(self):
        server.save({"provider":"devin","label":"Subscription","daily_limit":None})
        self.assertFalse(server.state()["credentials"][0]["has_secret"])
        with self.assertRaises(ValueError): server.save({"provider":"groq","label":"Bad","daily_limit":-1})
    def test_probe_snapshot(self):
        kid=server.save({"provider":"groq","label":"Test","secret":"fake-secret"})
        with patch.object(server,"probe",return_value={"checked_at":"2026-12-01T00:00:00Z","status":"catalog_only","metadata_calls":1,"models":[],"quota":{},"note":""}):
            server.check(kid)
        self.assertEqual(len(server.state()["checks"]),1)

if __name__=="__main__": unittest.main()
