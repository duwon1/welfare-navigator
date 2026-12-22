"""공공데이터 수집 결과 판정 테스트 (실제 API는 부르지 않는다)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import collect  # noqa: E402


class StrictCollectTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.gov_path = Path(folder.name) / "gov24.json"
        self.bok_path = Path(folder.name) / "bokjiro.json"

    def run_collect(self, strict, rows=1000, bokjiro=None):
        page = {"totalCount": 1000, "data": [{"서비스ID": str(i), "서비스명": f"혜택{i}"} for i in range(rows)]}
        bokjiro = {"return_value": [{"name": "복지로 혜택"}]} if bokjiro is None else bokjiro
        with mock.patch.object(collect, "OUT_PATH", self.gov_path), \
             mock.patch.object(collect, "BOKJIRO_PATH", self.bok_path), \
             mock.patch.object(collect, "fetch_page", return_value=page), \
             mock.patch.object(collect, "collect_bokjiro", **bokjiro):
            return collect.run("key", lambda m: None, strict=strict)

    def test_strict_fails_when_bokjiro_fails(self):
        self.assertFalse(self.run_collect(True, bokjiro={"side_effect": RuntimeError("복지로 실패")}))

    def test_strict_fails_when_bokjiro_is_empty(self):
        self.assertFalse(self.run_collect(True, bokjiro={"return_value": []}))

    def test_default_still_tolerates_bokjiro_failure(self):
        self.assertTrue(self.run_collect(False, bokjiro={"side_effect": RuntimeError("복지로 실패")}))

    def test_strict_fails_when_gov24_is_cut_short(self):
        self.assertFalse(self.run_collect(True, rows=899))

    def test_strict_passes_with_full_data(self):
        self.assertTrue(self.run_collect(True))
        self.assertEqual(len(json.loads(self.gov_path.read_text(encoding="utf-8"))["items"]), 1000)
        self.assertTrue(self.bok_path.exists())

    def test_strict_flag_sets_exit_code(self):
        with mock.patch.dict(collect.os.environ, {"DATA_GO_KR_KEY": "k"}), \
             mock.patch.object(collect, "run", return_value=False) as run:
            self.assertEqual(collect.main(["--strict"]), 1)
        self.assertTrue(run.call_args.kwargs["strict"])


if __name__ == "__main__":
    unittest.main()
