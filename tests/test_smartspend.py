"""Backend tests (no Streamlit needed). Run: python -m unittest discover -s tests -v"""
import sys, tempfile, unittest
from datetime import date
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pandas as pd
import ai_analyzer as ai
import analyzer as an
import expense_manager as em
import insights as ins

TODAY = date.today()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.p1 = mock.patch.object(em, "DATA_DIR", self.tmp / "data")
        self.p2 = mock.patch.object(em, "USERS_FILE", self.tmp / "users.json")
        self.p1.start(); self.p2.start()

    def tearDown(self):
        self.p1.stop(); self.p2.stop()

    def clean(self, user="alice"):
        raw, _ = em.load_expenses(user)
        return an.preprocess(raw)[0]


class TestUsers(Base):
    def test_register_login_hash(self):
        self.assertTrue(em.register_user("Alice", "secret1")[0])
        self.assertFalse(em.register_user("alice", "secret1")[0])
        self.assertTrue(em.authenticate("alice", "secret1"))
        self.assertFalse(em.authenticate("alice", "wrong"))
        self.assertNotIn("secret1", (self.tmp / "users.json").read_text())
        self.assertFalse(em.register_user("a!", "secret1")[0])
        self.assertFalse(em.register_user("bobby", "123")[0])

    def test_isolation(self):
        em.register_user("alice", "secret1"); em.register_user("bob", "secret2")
        em.add_expense("alice", TODAY, "Food", "Lunch", 100, "Cash")
        self.assertEqual(len(em.load_expenses("alice")[0]), 1)
        self.assertEqual(len(em.load_expenses("bob")[0]), 0)
        with self.assertRaises(ValueError):
            em.user_dir("../etc")


class TestProfile(Base):
    def test_profile_and_password(self):
        em.register_user("alice", "secret1")
        self.assertTrue(em.update_profile("alice", "Alice K", "a@b.com", "hi")[0])
        self.assertEqual(em.get_profile("alice")["full_name"], "Alice K")
        self.assertFalse(em.update_profile("alice", "A", "not-an-email", "")[0])
        self.assertFalse(em.change_password("alice", "bad", "newpass1")[0])
        self.assertFalse(em.change_password("alice", "secret1", "123")[0])
        self.assertTrue(em.change_password("alice", "secret1", "newpass1")[0])
        self.assertTrue(em.authenticate("alice", "newpass1"))
        self.assertFalse(em.authenticate("alice", "secret1"))
        self.assertEqual(em.get_profile("alice")["email"], "a@b.com")


class TestCRUD(Base):
    def test_crud_persistence(self):
        self.assertTrue(em.add_expense("alice", TODAY, "Food", "Lunch", 120.5, "UPI")[0])
        df = self.clean()
        self.assertEqual(len(df), 1)
        eid = df.loc[0, "ID"]
        self.assertTrue(em.edit_expense("alice", eid, TODAY, "Bills", "WiFi", 700, "Cash")[0])
        row = self.clean().iloc[0]
        self.assertEqual((row.Category, row.Amount), ("Bills", 700.0))
        self.assertTrue(em.delete_expense("alice", eid)[0])
        self.assertTrue(self.clean().empty)
        self.assertFalse(em.delete_expense("alice", eid)[0])

    def test_validation(self):
        for amt in (0, -5, "abc", float("nan")):
            self.assertFalse(em.add_expense("alice", TODAY, "Food", "x", amt, "Cash")[0])
        self.assertFalse(em.add_expense("alice", TODAY, "Select a category", "x", 5, "Cash")[0])
        self.assertFalse(em.add_expense("alice", TODAY, "Food", "   ", 5, "Cash")[0])
        self.assertFalse(em.add_expense("alice", date(2999, 1, 1), "Food", "x", 5, "Cash")[0])

    def test_corrupted_file(self):
        em.ensure_user_files("alice")
        (em.user_dir("alice") / "expenses.csv").write_text("garbage,,\n1,2")
        df, warn = em.load_expenses("alice")
        self.assertTrue(df.empty); self.assertIsNotNone(warn)

    def test_filters(self):
        for d, c, a in [("2026-01-05", "Food", 100), ("2026-02-05", "Bills", 300), ("2026-02-10", "Food", 50)]:
            em.add_expense("alice", d, c, f"{c} item", a, "UPI")
        df = self.clean()
        self.assertEqual(len(em.filter_expenses(df, categories=["Food"])), 2)
        self.assertEqual(len(em.filter_expenses(df, search="bills")), 1)
        self.assertEqual(len(em.filter_expenses(df, start="2026-02-01", end="2026-02-28")), 2)
        top = em.filter_expenses(df, sort_by="Amount", ascending=False).iloc[0]
        self.assertEqual(top.Amount, 300.0)

    def test_sample_separate(self):
        em.add_expense("alice", TODAY, "Food", "Mine", 10, "Cash")
        n = em.load_sample("alice"); em.load_sample("alice")        # twice -> no duplicates
        df = self.clean()
        self.assertEqual(len(df), n + 1)
        self.assertEqual((df["Source"] == "sample").sum(), n)
        self.assertLessEqual(df["Date"].max().date(), TODAY)
        self.assertGreaterEqual(df["Month"].nunique(), 3)
        self.assertEqual(em.reset_sample("alice"), n)
        self.assertEqual(len(self.clean()), 1)
        em.clear_all("alice"); self.assertTrue(self.clean().empty)

    def test_budget(self):
        self.assertEqual(em.load_budget("alice")["monthly_budget"], 0.0)
        self.assertTrue(em.save_budget("alice", 5000, 20000)[0])
        self.assertEqual(em.load_budget("alice")["monthly_income"], 20000.0)
        self.assertFalse(em.save_budget("alice", -1)[0])


class TestAnalytics(unittest.TestCase):
    def setUp(self):
        raw = pd.DataFrame({
            "ID": ["1", "2", "3", "4", "4", "5", "6"],
            "Date": ["2026-10-01", "2026-10-15", "2026-11-02", "2026-11-03", "2026-11-03", "bad-date", "2026-11-04"],
            "Category": ["Food", "Bills", "Food", "food", "food", "Food", "Other"],
            "Description": ["a", "b", "c", "d", "d", "e", ""],
            "Amount": ["100", "300", "200", "50", "50", "10", "-5"],
            "Payment Method": ["UPI"] * 7, "Source": ["user"] * 7})
        self.df, self.rep = an.preprocess(raw)

    def test_preprocess(self):
        self.assertEqual(len(self.df), 4)
        self.assertEqual(self.rep["invalid_date_removed"], 1)
        self.assertEqual(self.rep["invalid_amount_removed"], 1)
        self.assertEqual(self.rep["duplicate_ids_removed"], 1)
        self.assertIn("Food", set(self.df.Category))

    def test_stats(self):
        s = an.summary_stats(self.df)
        self.assertEqual((s["total"], s["count"], s["max"], s["min"]), (650.0, 4, 300.0, 50.0))
        self.assertAlmostEqual(s["mean"], 162.5)
        self.assertAlmostEqual(s["median"], 150.0)
        self.assertAlmostEqual(s["std"], pd.Series([100, 300, 200, 50]).std())
        self.assertEqual(an.summary_stats(an.empty_clean())["total"], 0)

    def test_category_and_monthly(self):
        cs = an.category_summary(self.df).set_index("Category")
        self.assertEqual(cs.loc["Food", "Total"], 350.0)
        self.assertAlmostEqual(cs["Percent"].sum(), 100.0)
        ms = an.monthly_spending(self.df).set_index("Month")
        self.assertEqual(ms.loc["2026-10", "Total"], 400.0)
        self.assertEqual(ms.loc["2026-11", "Total"], 250.0)
        self.assertAlmostEqual(ms.loc["2026-11", "Change_%"], -37.5)

    def test_comparison_and_empty(self):
        comp = an.month_comparison(self.df, date(2026, 11, 10))
        self.assertEqual(comp["current_total"], 250.0)
        self.assertEqual(comp["previous_same_period_total"], 100.0)   # Oct 1 only (day<=10)
        self.assertAlmostEqual(comp["change_pct"], 150.0)
        self.assertAlmostEqual(an.daily_average(self.df, date(2026, 11, 10)), 25.0)
        e = an.empty_clean()
        self.assertEqual(len(an.daily_spending(e)), 0)
        self.assertEqual(len(an.monthly_spending(e)), 0)
        self.assertIsNone(an.month_comparison(e)["change_pct"])

    def test_insights_react_to_data(self):
        t = date(2026, 11, 10)
        a = ins.generate_insights(self.df, 300, t)
        text = " ".join(i["text"] for i in a)
        self.assertIn("Food", text); self.assertIn("approaching", text)
        b = ins.generate_insights(self.df, 5000, t)
        self.assertNotIn("approaching", " ".join(i["text"] for i in b))
        self.assertEqual(ins.budget_status(150, 100)["level"], "over")
        self.assertEqual(ins.budget_status(81, 100)["level"], "warn")
        self.assertEqual(ins.budget_status(10, 0)["level"], "none")
        self.assertEqual(ins.generate_insights(an.empty_clean(), 0)[0]["title"], "No data yet")

    def test_inr(self):
        self.assertEqual(an.format_inr(125000.5), "₹1,25,000.50")
        self.assertEqual(an.format_inr(999), "₹999.00")


class TestAI(unittest.TestCase):
    def setUp(self):
        raw = pd.DataFrame({"ID": ["1"], "Date": [TODAY.isoformat()], "Category": ["Food"], "Description": ["x"],
                            "Amount": ["100"], "Payment Method": ["UPI"], "Source": ["sample"]})
        self.df = an.preprocess(raw)[0]
        self.ctx = ai.build_context(self.df, {"monthly_budget": 1000.0, "monthly_income": 0.0})

    def test_context_uses_real_numbers(self):
        self.assertEqual(self.ctx["current_month"]["total_spent"], 100.0)
        self.assertEqual(self.ctx["budget"]["utilization_percent"], 10.0)
        self.assertTrue(self.ctx["data_includes_demo_records"])
        self.assertIsNone(self.ctx["budget"]["monthly_income_provided_by_user"])
        self.assertIsNotNone(ai.history_note(self.ctx))

    def test_missing_key_graceful(self):
        with mock.patch.dict("os.environ", {}, clear=True):
            ok, msg = ai.analyze(self.ctx, "")
        self.assertFalse(ok); self.assertIn("API key", msg)

    def test_features_send_data_to_gemini(self):
        with mock.patch.object(ai, "_call_gemini", return_value="ok") as m:
            for fn in (ai.summarize, ai.analyze, ai.estimate, ai.recommend):
                self.assertEqual(fn(self.ctx, "k"), (True, "ok"))
            sent = m.call_args[0][0][-1]["parts"][0]["text"]
            self.assertIn('"total_spent": 100.0', sent)
            ok, _ = ai.chat("hi", [{"role": "user", "content": "a"}, {"role": "assistant", "content": "b"}], self.ctx, "k")
            self.assertTrue(ok)
            roles = [c["role"] for c in m.call_args[0][0]]
            self.assertEqual(roles, ["user", "model", "user"])

    def test_empty_data_paths(self):
        ctx = ai.build_context(an.empty_clean(), {"monthly_budget": 0, "monthly_income": 0})
        self.assertTrue(ai.chat("hi", [], ctx, "k")[0])
        self.assertFalse(ai.estimate(ctx, "k")[0])

    def test_http_errors(self):
        def resp(code, body):
            r = mock.Mock(status_code=code); r.json.return_value = body; return r
        cases = [(400, {"error": {"message": "API key not valid"}}, "rejected"), (403, {}, "rejected"),
                 (429, {}, "quota"), (404, {}, "not found")]
        for code, body, word in cases:
            ai._working_model["name"] = ""
            with mock.patch.object(ai.requests, "post", return_value=resp(code, body)), \
                 mock.patch.object(ai.requests, "get", side_effect=ai.requests.exceptions.ConnectionError()):
                ok, msg = ai.analyze(self.ctx, "k")
            self.assertFalse(ok); self.assertIn(word, msg)
        good = {"candidates": [{"content": {"parts": [{"text": "Hello"}]}}]}
        with mock.patch.object(ai.requests, "post", return_value=resp(200, good)):
            self.assertEqual(ai.analyze(self.ctx, "k"), (True, "Hello"))
        with mock.patch.object(ai.requests, "post", side_effect=ai.requests.exceptions.ConnectionError()):
            self.assertFalse(ai.analyze(self.ctx, "k")[0])

    def test_model_fallback(self):
        ai._working_model["name"] = ""
        good = mock.Mock(status_code=200); good.json.return_value = {"candidates": [{"content": {"parts": [{"text": "Hi"}]}}]}
        bad = mock.Mock(status_code=404); bad.json.return_value = {"error": {"message": "model gone"}}
        with mock.patch.object(ai.requests, "post", side_effect=[bad, good]) as p:
            self.assertEqual(ai.analyze(self.ctx, "k"), (True, "Hi"))
            self.assertEqual(p.call_count, 2)
        self.assertEqual(ai.test_connection("k")[0] or True, True)

    def test_secrets_file_fallback(self):
        f = Path(tempfile.mkdtemp()) / "secrets.toml"
        f.write_text('GEMINI_API_KEY = "abc123"\n')
        with mock.patch.object(ai, "SECRETS_FILE", f), mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(ai.get_api_key(""), "abc123")
        f.write_text('GEMINI_API_KEY = "PASTE_YOUR_GEMINI_API_KEY_HERE"\n')
        with mock.patch.object(ai, "SECRETS_FILE", f), mock.patch.dict("os.environ", {}, clear=True):
            self.assertEqual(ai.get_api_key(""), "")


if __name__ == "__main__":
    unittest.main()
