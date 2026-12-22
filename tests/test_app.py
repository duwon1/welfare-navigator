"""서버 시작과 공개 주소에서의 동작 테스트 (실제 API·AI는 쓰지 않는다)."""
import io
import os
import unittest
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, timedelta
from unittest import mock

import app as server
import chatbot


class FakeIndex:
    def __init__(self, days_old: float):
        self.n = 15777
        self.collected_at = (datetime.now() - timedelta(days=days_old)).isoformat(timespec="seconds")


class StartTests(unittest.TestCase):
    """PC에서 python app.py 로 켤 때."""

    def setUp(self):
        for target, value in ((server.limits, False),):
            patcher = mock.patch.object(target, "_local", value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(chatbot, "_gov", FakeIndex(3))
        patcher.start()
        self.addCleanup(patcher.stop)

    def start(self, fetched=0, **keys):
        """(출력, 서버를 켰는가)"""
        env = {"GROQ_API_KEY": "", "GEMINI_API_KEY": "", **keys}
        out = io.StringIO()
        with mock.patch.dict(os.environ, env), mock.patch.object(server.fetch_data, "main", return_value=fetched), \
             mock.patch.object(server.gov, "load_index", return_value=self.fresh), \
             mock.patch.object(server.app, "run") as run, redirect_stdout(out):
            server.start()
        return out.getvalue(), run.called

    fresh = FakeIndex(0)

    def test_needs_only_an_ai_key(self):
        for key in ("GROQ_API_KEY", "GEMINI_API_KEY"):
            with self.subTest(key=key):
                self.assertTrue(self.start(**{key: "secret-value"})[1])
        out, started = self.start()
        self.assertFalse(started)
        self.assertIn("GROQ_API_KEY", out)

    def test_uses_the_newest_data(self):
        out, _ = self.start(GROQ_API_KEY="secret-value")
        self.assertIs(chatbot._gov, self.fresh)
        self.assertNotIn("secret-value", out)

    def test_keeps_old_data_when_download_fails(self):
        old = chatbot._gov
        self.assertTrue(self.start(fetched=1, GROQ_API_KEY="k")[1])
        self.assertIs(chatbot._gov, old)

    def test_does_not_start_without_any_data(self):
        chatbot._gov = None
        self.assertFalse(self.start(fetched=1, GROQ_API_KEY="k")[1])

    def test_runs_without_demo_code(self):
        self.start(GROQ_API_KEY="k")
        self.assertFalse(server.limits.is_public())


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.client = server.app.test_client()

    def test_page_has_no_key_inputs_or_settings(self):
        html = self.client.get("/").get_data(as_text=True)
        for word in ("groqKey", "geminiKey", "dataKey", "settingsBtn", "localStorage"):
            self.assertNotIn(word, html)

    def test_removed_routes_are_gone(self):
        self.assertEqual(self.client.get("/api/config").status_code, 404)
        self.assertEqual(self.client.post("/api/collect").status_code, 404)

    def test_key_headers_are_ignored(self):
        with mock.patch.object(server.chatbot, "turn", return_value={"answer": "ok", "mode": "ai", "tokens": 0}) as ans:
            self.client.post("/api/chat", json={"message": "안녕"}, headers={"X-Groq-Key": "abc"})
        self.assertEqual(ans.call_args.args, ({"message": "안녕"},))   # 키는 넘기지 않는다


class PublicSiteTests(unittest.TestCase):
    """공개 주소(Vercel)에서의 동작."""
    PRIVACY = "입력한 내용은 AI 업체로 전송됩니다. 주민등록번호 같은 개인정보는 넣지 마세요."
    NOTICE = "이 서비스는 AI와 대화하며 혜택을 찾아요. 체험 링크로 들어오면 바로 써 볼 수 있어요."

    def setUp(self):
        self.client = server.app.test_client()
        server._recent.clear()
        self.addCleanup(server._recent.clear)
        old = chatbot._gov
        self.addCleanup(lambda: setattr(chatbot, "_gov", old))

    @contextmanager
    def _env(self, local=False, **values):
        clean = {k: v for k, v in os.environ.items() if k != "DEMO_CODE"}
        with mock.patch.dict(os.environ, {**clean, **values}, clear=True), \
             mock.patch.object(server.limits, "_local", local):
            yield

    def _ask(self, headers=None):
        reply = {"answer": "ok", "mode": "ai", "tokens": 3}
        with mock.patch.object(server.chatbot, "turn", return_value=reply) as ans:
            res = self.client.post("/api/chat", json={"message": "월세"}, headers=headers or {})
        return res, ans

    def test_site_is_treated_as_public_unless_started_on_pc(self):
        with mock.patch.dict(os.environ, {}, clear=True):      # VERCEL 변수가 없어도 AI가 열리면 안 된다
            self.assertIs(self._ask()[1].call_args.kwargs["use_ai"], False)

    def test_only_the_right_code_opens_ai(self):
        with self._env(DEMO_CODE="abc"):
            for code, expected in (("abc", True), ("wrong", False), (None, False)):
                with self.subTest(code=code):
                    res, ans = self._ask({"X-Demo-Code": code} if code else None)
                    self.assertIs(ans.call_args.kwargs["use_ai"], expected)
                    self.assertIs(res.get_json()["ai_open"], expected)
                    self.assertNotIn("abc", res.get_data(as_text=True))

    def test_code_may_contain_any_characters(self):
        from urllib.parse import quote
        with self._env(DEMO_CODE="가 나&+%"):     # 브라우저는 encodeURIComponent로 보낸다
            self.assertTrue(self._ask({"X-Demo-Code": quote("가 나&+%")})[1].call_args.kwargs["use_ai"])

    def test_total_tokens_are_not_public(self):
        with self._env(DEMO_CODE="abc"):
            self.assertNotIn("total_tokens", self._ask()[0].get_json())
            self.assertNotIn("사용 토큰", self.client.get("/").get_data(as_text=True))
        with self._env(local=True):
            self.assertIn("total_tokens", self._ask()[0].get_json())
            self.assertIn("사용 토큰", self.client.get("/").get_data(as_text=True))

    def test_public_visitors_have_separate_limits(self):
        with self._env():
            codes = {self._ask({"X-Forwarded-For": f"203.0.113.{i}"})[0].status_code for i in range(21)}
        self.assertEqual(codes, {200})

    def test_same_public_visitor_is_limited(self):
        with self._env():
            codes = [self._ask({"X-Forwarded-For": "203.0.113.7"})[0].status_code for _ in range(21)]
        self.assertEqual((codes[19], codes[20]), (200, 429))

    def test_forwarded_header_is_ignored_on_pc(self):
        with self._env(local=True):
            codes = [self._ask({"X-Forwarded-For": f"203.0.113.{i}"})[0].status_code for i in range(21)]
        self.assertEqual(codes[20], 429)

    def test_huge_request_is_rejected(self):
        res = self.client.post("/api/chat", data=b"x" * 70000, content_type="application/json")
        self.assertEqual(res.status_code, 413)

    def test_page_shows_privacy_notice_and_data_date(self):
        chatbot._gov = FakeIndex(0)
        html = self.client.get("/").get_data(as_text=True)
        self.assertIn(self.PRIVACY, html)
        self.assertIn("데이터 기준일 " + datetime.now().strftime("%Y-%m-%d"), html)
        chatbot._gov = None
        self.assertNotIn("데이터 기준일", self.client.get("/").get_data(as_text=True))

    def test_condition_names_keep_their_order(self):
        html = self.client.get("/").get_data(as_text=True)
        self.assertLess(html.index('"job_seeking"'), html.index('"business"'))

    def test_demo_notice_only_on_public_site(self):
        with self._env():
            self.assertIn(self.NOTICE, self.client.get("/").get_data(as_text=True))
        with self._env(local=True):
            self.assertNotIn(self.NOTICE, self.client.get("/").get_data(as_text=True))

    def test_search_engines_are_told_to_stay_out(self):
        self.assertEqual(self.client.get("/").headers["X-Robots-Tag"], "noindex")
        robots = self.client.get("/robots.txt")
        self.assertEqual(robots.get_data(as_text=True), "User-agent: *\nDisallow: /\n")
        self.assertEqual(robots.mimetype, "text/plain")


if __name__ == "__main__":
    unittest.main()
