"""혜택 글을 미리 읽는 작업 테스트. AI 응답은 가짜 JSON을 쓴다."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import llm  # noqa: E402
import reader  # noqa: E402


def item(id, name="월세 지원", org="보건복지부", org_type="중앙행정기관", views=0, source="정부24", **values):
    return {"id": id, "name": name, "org": org, "org_type": org_type, "views": views, "source": source, "summary": "요약", "target": "대상", "benefit": "내용", "deadline": "상시", **values}


def row(number, **values):
    return {"number": number, "money": [], "period": {}, "income": {}, "area": {}, "say": ["방값"], "same": 0, **values}


class ReadTests(unittest.TestCase):
    def read(self, items, rows, all_items=None):
        def chat(messages, **kwargs):
            self.sent, self.options = messages[-1]["content"], kwargs
            return json.dumps({"records": rows}, ensure_ascii=False), 9, "m"
        return reader.read(items, reader.Similar(all_items or items), chat)

    def test_each_benefit_gets_its_own_record(self):
        items = [item("a"), item("b", "난방비 지원")]
        got = self.read(items, [row(2, say=["보일러"]), row(1), row(9), row(True), "x"])
        self.assertEqual({i: r["say"] for i, r in got.items()}, {"a": ["방값"], "b": ["보일러"]})
        self.assertEqual(got["a"]["key"], reader.key(items[0], []))
        self.assertIn("[혜택 1] 월세 지원", self.sent)
        self.assertEqual(self.options["schema"], reader.SCHEMA)

    def test_bokjiro_target_is_a_search_word_and_is_not_sent(self):
        self.read([item("a", source="복지로", target="검색용 주제")], [])
        self.assertNotIn("검색용 주제", self.sent)

    def test_the_same_benefit_is_picked_from_similar_ones_of_the_same_office(self):
        ours = item("w1", "청년월세 지원사업", "국토교통부 청년주거정책과", source="복지로")
        others = [item("g1", "청년월세 지원", "국토교통부"), item("g2", "청년월세 지원", "경기도 부천시", "시군구"), item("g3", "도로 보수", "국토교통부")]
        got = self.read([ours], [row(1, same=1)], [ours, *others])
        self.assertEqual(got["w1"]["same"], "g1")
        self.assertIn("1. 청년월세 지원", self.sent)
        self.assertNotIn("부천", self.sent)
        for wrong in (0, 9, "1", None):
            self.assertEqual(self.read([ours], [row(1, same=wrong)], [ours, *others])["w1"]["same"], "")
        self.read([others[0]], [], [ours, *others])
        self.assertNotIn("비슷한 이름", self.sent)            # 정부24 쪽에서는 묻지 않는다

    def test_unreadable_reply_reads_nothing(self):
        for text in ("엉뚱한 말", '{"records": 3}', "[1]"):
            with self.subTest(text=text):
                self.assertEqual(reader.read([item("a")], reader.Similar([]), lambda *_, **__: (text, 1, "m")), {})


class PlanTests(unittest.TestCase):
    def test_national_benefits_first_then_the_most_viewed(self):
        items = [item("local", org="경기도 부천시", org_type="시군구", views=900), item("low", views=1), item("high", views=5), item("local2", org="경기도 부천시", org_type="시군구", views=950)]
        self.assertEqual([it["id"] for it in reader.unread(items, {}, reader.Similar([]))], ["high", "low", "local2", "local"])

    def test_only_new_or_changed_texts_are_read(self):
        old = [item("a"), item("b")]
        done = {it["id"]: {"key": reader.key(it, [])} for it in old}
        none = reader.Similar([])
        self.assertEqual(reader.unread(old, done, none), [])
        self.assertEqual([it["id"] for it in reader.unread([item("a", views=99), item("b", benefit="바뀐 내용"), item("c")], done, none)], ["b", "c"])      # 조회수는 글이 아니다
        with mock.patch.object(reader, "PROMPT", "새 지시문"):
            self.assertEqual(len(reader.unread(old, done, none)), 2)

    def test_read_again_when_a_similar_benefit_appears(self):
        """정부24에 같은 혜택이 나중에 올라오면 같은 것인지 다시 물어야 한다"""
        ours = item("w", "청년월세 지원사업", source="복지로")
        done = {"w": {"key": reader.key(ours, [])}}
        self.assertEqual(reader.unread([ours], done, reader.Similar([])), [])
        self.assertEqual(reader.unread([ours], done, reader.Similar([item("g", "청년월세 지원")])), [ours])


class MainTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.data = Path(folder.name)
        for name, source in (("gov24_services.json", "g"), ("bokjiro_services.json", "w")):
            items = [{k: v for k, v in item(f"{source}{n}", f"혜택 {source} {n}", views=n).items() if k != "source"} for n in range(12)]
            (self.data / name).write_text(json.dumps({"items": items}), encoding="utf-8")

    def run_main(self, calls="300", fail_after=99, broken=()):
        count = 0

        def chat(messages, **kwargs):
            nonlocal count
            count += 1
            if count > fail_after or any(f"] {name}\n" in messages[-1]["content"] for name in broken):
                raise llm.LLMUnavailable("한도")
            numbers = [int(line.split("]")[0][4:]) for line in messages[-1]["content"].splitlines() if line.startswith("[혜택 ")]
            return json.dumps({"records": [row(n) for n in numbers]}, ensure_ascii=False), 9, "m"
        with mock.patch.object(reader, "DATA", self.data), mock.patch.object(reader.llm, "chat", side_effect=chat), mock.patch.object(reader.time, "sleep"), \
             mock.patch.dict("os.environ", {"READ_CALLS": calls}):
            reader.main()
        path = self.data / "readings.json"
        return count, json.loads(path.read_text(encoding="utf-8"))["records"] if path.exists() else {}

    def test_reads_everything_once_and_then_nothing(self):
        calls, records = self.run_main()
        self.assertEqual((calls, len(records)), (3, 24))
        self.assertEqual(self.run_main()[0], 0)

    def test_stops_at_the_daily_number_and_goes_on_the_next_day(self):
        calls, records = self.run_main("2")
        self.assertEqual((calls, len(records)), (2, 20))
        calls, records = self.run_main("2")
        self.assertEqual((calls, len(records)), (1, 24))

    def test_what_was_read_before_the_limit_is_kept(self):
        with mock.patch.object(reader, "BATCH", 5):
            calls, records = self.run_main(fail_after=1)
        self.assertEqual((len(records), calls), (5, 1 + reader.GIVE_UP))

    def test_a_benefit_that_cannot_be_read_does_not_block_the_others(self):
        """늘 실패하는 글이 앞자리를 차지하면 날마다 거기서 멈춘다"""
        broken = ("혜택 g 11", "혜택 g 1", "혜택 w 5")
        with mock.patch.object(reader, "BATCH", 5):
            for _ in range(4):
                records = self.run_main(broken=broken)[1]
        self.assertEqual({f"{s}{n}" for s in "gw" for n in range(12)} - set(records), {"g11", "g1", "w5"})

    def test_a_day_without_the_ai_does_not_change_the_order(self):
        self.run_main(fail_after=0)
        with mock.patch.object(reader, "BATCH", 12):
            self.assertEqual(self.run_main()[0], 2)            # 낱개로 다시 읽느라 횟수를 쓰지 않는다

    def test_exact_duplicates_are_read_once(self):
        (self.data / "bokjiro_services.json").write_text((self.data / "gov24_services.json").read_text(encoding="utf-8").replace('"id": "g', '"id": "w'), encoding="utf-8")
        self.assertEqual(len(self.run_main()[1]), 12)

    def test_stops_when_the_time_is_up_and_saves(self):
        """작업이 시간 초과로 끊기면 읽은 것을 모두 잃는다"""
        self.run_main("1")
        with mock.patch.object(reader, "MAX_SECONDS", -1):
            calls, records = self.run_main()
        self.assertEqual((calls, len(records)), (0, 10))

    def test_records_of_benefits_that_are_gone_are_removed(self):
        self.run_main()
        (self.data / "bokjiro_services.json").write_text('{"items": []}', encoding="utf-8")
        self.assertEqual(len(self.run_main()[1]), 12)


if __name__ == "__main__":
    unittest.main()
