"""배포할 때 미리 받아 둔 데이터 파일을 가져오는 테스트 (실제 다운로드는 하지 않는다)."""
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import fetch_data  # noqa: E402

GOOD = {"gov24_services.json": json.dumps({"items": [{"name": "가"}]}), "bokjiro_services.json": json.dumps({"items": [{"name": "나"}]})}


def archive(files):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return buffer.getvalue()


class FetchDataTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name) / "data"

    def fetch(self, *replies, read=OSError("없음")):
        """read: AI가 읽어 둔 것을 받을 때의 답"""
        replies = [*replies, *[read] * (1 if isinstance(read, bytes) else fetch_data.RETRIES)]
        replies = [io.BytesIO(r) if isinstance(r, bytes) else r for r in replies]
        with mock.patch.object(fetch_data, "DATA_DIR", self.folder), mock.patch.object(fetch_data.time, "sleep"), \
             mock.patch.object(fetch_data.urllib.request, "urlopen", side_effect=replies):
            return fetch_data.main()

    def test_files_are_written(self):
        self.assertEqual(self.fetch(archive(GOOD)), 0)
        self.assertEqual({p.name: p.read_text(encoding="utf-8") for p in self.folder.iterdir()}, GOOD)

    def test_what_the_ai_read_comes_along(self):
        self.assertEqual(self.fetch(archive(GOOD), read=archive({"readings.json": '{"records": {"a": {}}}'})), 0)
        self.assertEqual({p.name for p in self.folder.iterdir()}, {*GOOD, "readings.json"})

    def test_the_site_is_built_without_what_the_ai_read(self):
        for read in (OSError("없음"), b"not a zip", archive({"readings.json": "x"}), archive({"other.json": "{}"})):
            with self.subTest(read=read):
                self.assertEqual(self.fetch(archive(GOOD), read=read), 0)
                self.assertEqual({p.name for p in self.folder.iterdir()}, set(GOOD))

    def test_dropped_connection_is_retried(self):
        self.assertEqual(self.fetch(ConnectionResetError("끊김"), archive(GOOD)), 0)

    def test_bad_archive_fails_and_writes_nothing(self):
        for name, body in (("깨진 파일", b"not a zip"), ("하나 빠짐", archive({"gov24_services.json": GOOD["gov24_services.json"]})),
                           ("빈 목록", archive({**GOOD, "bokjiro_services.json": '{"items": []}'})),
                           ("JSON 아님", archive({**GOOD, "bokjiro_services.json": "x"}))):
            with self.subTest(name=name):
                self.assertEqual(self.fetch(body), 1)
                self.assertFalse(self.folder.exists())

    def test_gives_up_after_retries(self):
        self.assertEqual(self.fetch(*[ConnectionResetError("끊김")] * fetch_data.RETRIES), 1)

    def test_other_files_in_the_archive_are_ignored(self):
        self.assertEqual(self.fetch(archive({**GOOD, "../evil.txt": "x"})), 0)
        self.assertEqual({p.name for p in self.folder.iterdir()}, set(GOOD))
        self.assertFalse((self.folder.parent / "evil.txt").exists())


if __name__ == "__main__":
    unittest.main()
