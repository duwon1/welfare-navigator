"""혜택 자료를 읽어 합치고 글자로 찾는 테스트. 작은 자료를 직접 만들어 쓴다."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import gov  # noqa: E402


def item(name, org="보건복지부", org_type="중앙행정기관", **values):
    return {"id": name, "name": name, "summary": "", "target": "", "benefit": "", "deadline": "", "org": org, "org_type": org_type, "views": 0, **values}


class LoadTests(unittest.TestCase):
    def load(self, gov24, bokjiro, records=None):
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / name for name in ("g.json", "b.json", "r.json")]
            for path, items in zip(paths, (gov24, bokjiro)):
                path.write_text(json.dumps({"collected_at": "2026-12-22", "items": items}), encoding="utf-8")
            if records is not None:
                paths[2].write_text(json.dumps({"records": records}), encoding="utf-8")
            with mock.patch.multiple(gov, DATA_PATH=paths[0], BOKJIRO_PATH=paths[1], READ_PATH=paths[2]):
                return gov.load_index()

    def names(self, *args):
        return [it["name"] for it in self.load(*args).items]

    def test_the_same_name_and_office_is_kept_once_with_all_its_views(self):
        index = self.load([item("장수 수당", "경기도 화성시", "시군구", views=5)], [item("장수수당", "경기도 화성시", "시군구", id="w", views=7)])
        self.assertEqual([(it["name"], it["views"]) for it in index.items], [("장수 수당", 12)])
        self.assertEqual(len(self.names([item("장수수당", "경기도 화성시", "시군구")], [item("장수수당", "경기도 수원시", "시군구")])), 2)

    def test_whether_other_names_are_the_same_benefit_is_what_the_ai_read(self):
        ours, theirs = item("청년월세 지원", "국토교통부", views=5), item("청년월세 지원사업", "국토교통부 청년주거정책과", id="w", views=7)
        self.assertEqual(self.names([ours], [theirs]), ["청년월세 지원", "청년월세 지원사업"])
        index = self.load([ours], [theirs], {"w": {"same": "청년월세 지원"}})
        self.assertEqual([(it["name"], it["views"]) for it in index.items], [("청년월세 지원", 12)])
        for record in ({"same": "없는 것"}, {"same": "w"}, {"same": ""}, {}):
            with self.subTest(record=record):
                self.assertEqual(len(self.names([ours], [theirs], {"w": record})), 2)
        self.assertEqual(len(self.names([item("청년월세 지원", "보건복지부")], [theirs], {"w": {"same": "청년월세 지원"}})), 2)      # 기관이 다르면 합치지 않는다

    def test_benefits_without_a_reading_still_come(self):
        index = self.load([item("월세 지원")], [])
        self.assertEqual(index.items[0]["facts"]["amount"], None)
        self.assertEqual(index.collected_at, "2026-12-22")

    def test_organization_without_a_name_does_not_stop_the_service(self):
        self.assertEqual(gov.GovIndex([item("이름 없는 기관", "", "시군구"), item("월세 지원")]).n, 2)


class SearchTests(unittest.TestCase):
    def found(self, items, said):
        index = gov.GovIndex(items)
        return [index.items[i]["name"] for i in index.scores(said)]

    def test_words_the_ai_wrote_for_the_benefit_are_searched(self):
        items = [item("에너지바우처", facts={"say": ["난방비 걱정"]}), item("문화누리카드", facts={"say": ["영화 보고 싶어요"]}), item("기초연금")]
        self.assertEqual(self.found(items, "난방비"), ["에너지바우처"])

    def test_only_the_front_of_a_long_text_is_searched(self):
        """AI가 읽으라고 길게 받은 뒷부분 때문에 찾는 결과가 바뀌지 않게 한다"""
        self.assertEqual(self.found([item("가나", benefit="다" * 300 + " 난방비", target="라" * 300 + " 난방비"), item("난방비 지원")], "난방비"), ["난방비 지원"])


if __name__ == "__main__":
    unittest.main()
