"""공공데이터 수집 결과 판정 테스트 (실제 API는 부르지 않는다)."""
import http.client
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import collect  # noqa: E402


class CollectTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.gov_path = Path(folder.name) / "gov24.json"
        self.bok_path = Path(folder.name) / "bokjiro.json"

    def run_collect(self, rows=1000, bokjiro=None, conditions=1000):
        page = {"totalCount": 1000, "data": [{"서비스ID": str(i), "서비스명": f"혜택{i}"} for i in range(rows)]}
        cond = {"totalCount": conditions, "data": [{"서비스ID": str(i), "JA0110": 19, "JA0111": 34, "JA0327": "Y", "JA0326": None}
                                                  for i in range(conditions)]}

        def fetch(key, page_no, url=collect.BASE_URL):
            if url == collect.CONDITIONS_URL:
                if isinstance(conditions, int) and conditions == 0:
                    raise RuntimeError("조건 실패")
                return cond
            return page
        bokjiro = {"return_value": [{"name": "복지로 혜택"}]} if bokjiro is None else bokjiro
        with mock.patch.object(collect, "OUT_PATH", self.gov_path), \
             mock.patch.object(collect, "BOKJIRO_PATH", self.bok_path), \
             mock.patch.object(collect, "fetch_page", side_effect=fetch), \
             mock.patch.object(collect, "collect_bokjiro", **bokjiro):
            return collect.run("key", lambda m: None)

    def test_fails_when_bokjiro_fails(self):
        self.assertFalse(self.run_collect(bokjiro={"side_effect": RuntimeError("복지로 실패")}))

    def test_fails_when_gov24_is_cut_short(self):
        self.assertFalse(self.run_collect(rows=899))

    def test_passes_with_full_data(self):
        self.assertTrue(self.run_collect())
        self.assertEqual(len(json.loads(self.gov_path.read_text(encoding="utf-8"))["items"]), 1000)
        self.assertTrue(self.bok_path.exists())

    def test_failure_leaves_the_old_files_alone(self):
        self.assertFalse(self.run_collect(bokjiro={"side_effect": RuntimeError("복지로 실패")}))
        self.assertFalse(self.gov_path.exists() or self.bok_path.exists())

    def saved(self):
        return json.loads(self.gov_path.read_text(encoding="utf-8"))["items"]

    def test_conditions_are_joined_by_service_id(self):
        self.assertTrue(self.run_collect())
        self.assertEqual(self.saved()[0]["cond"], {"age": [19, 34], "flags": ["JA0327"]})

    def test_fails_when_conditions_are_short(self):
        self.assertFalse(self.run_collect(conditions=899))
        self.assertFalse(self.run_collect(conditions=0))

    def test_parse_conditions(self):
        for row, expected in (
            ({"JA0110": None, "JA0111": None, "JA0327": "Y"}, {"age": None, "flags": ["JA0327"]}),
            ({"JA0110": 65, "JA0111": None}, {"age": [65, 120], "flags": []}),
            ({"JA0110": 0, "JA0111": 0}, {"age": None, "flags": []}),
            ({"JA0110": "19", "JA0111": "34", "JA0101": "N", "서비스명": "Y"}, {"age": [19, 34], "flags": []}),
        ):
            with self.subTest(row=row):
                self.assertEqual(collect.parse_conditions(row), expected)

    def test_long_texts_are_kept_for_the_ai_to_read(self):
        got = collect.normalize({"서비스ID": "1", "지원대상": "가" * 5000, "지원내용": "나" * 5000})
        self.assertEqual((len(got["target"]), len(got["benefit"])), (1000, 1000))

    def test_collected_time_is_korean(self):
        self.run_collect()
        self.assertTrue(json.loads(self.gov_path.read_text(encoding="utf-8"))["collected_at"].endswith("+09:00"))

    def test_bad_key_never_appears_in_output(self):
        out = io.StringIO()
        with mock.patch.dict(collect.os.environ, {"DATA_GO_KR_KEY": " secret key "}), redirect_stdout(out):
            self.assertEqual(collect.main(), 1)              # 공백이 든 키는 요청을 보내기 전에 오류가 난다
        self.assertNotIn("secret", out.getvalue())


class BokjiroTests(unittest.TestCase):
    """복지로는 중앙부처와 지자체를 따로 받는다. 한쪽만 빠져도 알아채야 한다."""

    def collect(self, central, local):
        def page(url):
            total, rows = central if url.startswith(collect.BOKJIRO_CENTRAL) else local
            first = "pageNo=1&" in url
            items = "".join(f"<servList><servId>{i}</servId><servNm>혜택{i}</servNm></servList>" for i in range(rows if first else 0))
            return collect.ET.fromstring(f"<r><totalCount>{total}</totalCount>{items}</r>")
        with mock.patch.object(collect, "_xml_page", side_effect=page):
            return collect.collect_bokjiro("key", lambda m: None)

    def test_full_data_passes(self):
        self.assertEqual(len(self.collect((10, 10), (100, 100))), 110)

    def test_one_missing_or_short_source_fails(self):
        for central, local in (((10, 10), (0, 0)), ((0, 0), (100, 100)), ((10, 10), (100, 89))):
            with self.subTest(central=central, local=local), self.assertRaises(RuntimeError):
                self.collect(central, local)


class AuthErrorTests(unittest.TestCase):
    def test_wrong_key_fails_fast_with_clear_message(self):
        import urllib.error
        err = urllib.error.HTTPError("http://x?serviceKey=secret", 401, "Unauthorized", {}, None)
        with mock.patch.object(collect.urllib.request, "urlopen", side_effect=err), \
             mock.patch.object(collect.time, "sleep") as sleep:
            with self.assertRaises(collect.AuthError) as ctx:
                collect.fetch_page("secret", 1)
        sleep.assert_not_called()                        # 다시 시도하지 않는다
        self.assertNotIn("secret", str(ctx.exception))


class RetryTests(unittest.TestCase):
    """공공데이터 서버가 중간에 연결을 끊어도 다시 시도한다."""
    DROPS = (http.client.RemoteDisconnected("끊김"), ConnectionResetError("끊김"), http.client.IncompleteRead(b""))

    def test_dropped_connection_is_retried(self):
        for name, call, body in (("정부24", lambda: collect.fetch_page("k", 1), b'{"data": []}'),
                                 ("복지로", lambda: collect._xml_page("http://x"), b"<r><resultCode>0</resultCode></r>")):
            for drop in self.DROPS:
                with self.subTest(name=name, drop=type(drop).__name__), \
                     mock.patch.object(collect.time, "sleep"), \
                     mock.patch.object(collect.urllib.request, "urlopen", side_effect=[drop, io.BytesIO(body)]) as opened:
                    self.assertIsNotNone(call())
                    self.assertEqual(opened.call_count, 2)

    def test_gives_up_without_showing_the_address(self):
        with mock.patch.object(collect.time, "sleep"), \
             mock.patch.object(collect.urllib.request, "urlopen", side_effect=ConnectionResetError("serviceKey=secret")):
            for call in (lambda: collect.fetch_page("secret", 1), lambda: collect._xml_page("http://x?serviceKey=secret")):
                with self.assertRaises(RuntimeError) as ctx:
                    call()
                self.assertNotIn("secret", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
