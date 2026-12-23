"""말에서 지역을 읽고 혜택을 찾는 테스트. 작은 자료를 직접 만들어 쓴다."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import conditions  # noqa: E402
import gov  # noqa: E402
import understand  # noqa: E402

CITIES = ("부산광역시 해운대구", "부산광역시 북구", "부산광역시 중구", "대구광역시 북구", "대구광역시 중구", "대구광역시 동구", "서울특별시 중구", "서울특별시 성동구", "인천광역시 계양구",
          "경기도 고양시", "경기도 광주시", "경기도 시흥시", "충청북도 청주시", "충청남도 천안시", "경상북도 포항시", "경상북도 청도군", "경상북도 영양군", "경상북도 구미시",
          "강원특별자치도 양구군", "강원특별자치도 고성군", "경상남도 고성군", "전남광주통합특별시 구례군", "전남광주통합특별시 북구", "전북특별자치도 장수군", "전북특별자치도 무주군",
          "제주특별자치도 제주시", "서울특별시 영등포구", "서울특별시 도봉구", "대구광역시 남구", "부산광역시 남구")


def item(name, org="보건복지부", org_type="중앙행정기관", **values):
    return {"id": name, "name": name, "summary": "", "target": "", "benefit": "", "org": org, "org_type": org_type, "views": 0, **values}


INDEX = gov.GovIndex([item(f"{city} 안내", city, "시군구") for city in CITIES])


class RegionTests(unittest.TestCase):
    def resolve(self, text, **known):
        return understand.resolve_region(INDEX, text, conditions.clean_state(known))

    def test_region_names_are_read_from_the_front_of_a_word(self):
        """'해운대구' 속의 '대구', '청주시흥덕구' 속의 '시흥'은 사는 곳이 아니다"""
        for said, expected in (
            ("해운대구", ["부산광역시", "해운대구"]), ("계양구", ["인천광역시", "계양구"]), ("전남 구례", ["전남광주통합특별시", "구례군"]), ("전남구례군", ["전남광주통합특별시", "구례군"]),
            ("천안시 동남구", ["충청남도", "천안시"]), ("포항시 북구", ["경상북도", "포항시"]), ("포항 남구", ["경상북도", "포항시"]), ("고양시 덕양구", ["경기도", "고양시"]),
            ("고양시 일산동구", ["경기도", "고양시"]), ("청주시 흥덕구", ["충청북도", "청주시"]), ("청주시흥덕구", ["충청북도", "청주시"]),
            ("경기도 광주", ["경기도", "광주시"]), ("경기 광주시", ["경기도", "광주시"]), ("광주", ["전남광주통합특별시", ""]), ("광주시", ["전남광주통합특별시", ""]),
            ("광주광역시 북구", ["전남광주통합특별시", "북구"]), ("대구 북구", ["대구광역시", "북구"]), ("서울시 성동구", ["서울특별시", "성동구"]), ("서울특별시 중구", ["서울특별시", "중구"]),
            ("제주시", ["제주특별자치도", "제주시"]), ("제주도", ["제주특별자치도", ""]), ("경상남도 고성", ["경상남도", "고성군"]), ("시흥", ["경기도", "시흥시"]), ("경기시흥시", ["경기도", "시흥시"]), ("서울도봉구", ["서울특별시", "도봉구"]), ("서울시성동구", ["서울특별시", "성동구"]), ("고양시 경기도", ["경기도", "고양시"]),
        ):
            with self.subTest(said=said):
                self.assertEqual(self.resolve(said), expected)

    def test_unclear_places_are_not_guessed(self):
        for said in ("충청도", "중구", "고성", "화성", ""):
            with self.subTest(said=said):
                self.assertIsNone(self.resolve(said))
        self.assertEqual(self.resolve("중구", region=["대구광역시", ""]), ["대구광역시", "중구"])      # 아는 시·도 안에서 찾는다

    def test_organization_without_a_name_does_not_stop_the_service(self):
        index = gov.GovIndex([item("이름 없는 기관", "", "시군구"), item("월세 지원")])
        self.assertEqual(index.n, 2)

    def test_dash_for_the_city_means_the_whole_province(self):
        """복지로에는 '서울특별시 -'라고 적힌 혜택이 있다"""
        index = gov.GovIndex([item("교육참여수당", "서울특별시 -", "시군구")])
        for region, expected in ((["서울특별시", "종로구"], "match"), (["경기도", "부천시"], "mismatch")):
            self.assertEqual(conditions.judge(index.items[0], conditions.clean_state({"region": region}))["region"], expected)

    def test_region_of_an_institution_is_read_from_whole_names(self):
        orgs = {"재단법인영등포구미래교육재단": ["서울특별시", "영등포구"], "재단법인광주시문화재단": ["경기도", "광주시"], "광주도시관리공사": ["경기도", "광주시"],
                "재단법인세종문화회관": ["서울특별시", "중구"], "재단법인고성교육재단": ["경상남도", "고성군"], "(주)벡스코": ["부산광역시", "해운대구"]}
        wrong = {"재단법인영등포구미래교육재단": ["경상북도", "구미시"], "재단법인광주시문화재단": ["전남광주통합특별시", "북구"], "광주도시관리공사": ["전남광주통합특별시", "북구"],
                 "재단법인세종문화회관": ["세종특별자치시", ""], "재단법인고성교육재단": ["강원특별자치도", "고성군"], "(주)벡스코": ["서울특별시", "중구"]}
        index = gov.GovIndex([*(item(f"{c} 안내", c, "시군구") for c in CITIES), *(item(org, org, "지방출자_출연기관") for org in orgs)])
        for it in index.items[len(CITIES):]:
            with self.subTest(org=it["org"]):
                judge = lambda region: conditions.judge(it, conditions.clean_state({"region": region}))["region"]
                self.assertEqual((judge(orgs[it["org"]]), judge(wrong[it["org"]])), ("match", "unknown"))


class SearchTests(unittest.TestCase):
    def test_region_letters_inside_other_words_are_kept(self):
        """'장수수당'의 장수는 장수군이 아니고, '무주택'의 무주는 무주군이 아니다"""
        names = ["장수수당", "영양플러스", "무주택 청년 월세", "수당 안내", "플러스 카드", "청년 월세"]
        index = gov.GovIndex([*(item(f"{c} 안내", c, "시군구") for c in CITIES), *(item(n) for n in names)])
        for said in ("장수수당", "영양플러스", "무주택 청년 월세"):
            with self.subTest(said=said):
                found = index.scores(said)
                self.assertEqual(index.items[max(found, key=lambda i: found[i][0])]["name"], said)

    def test_region_said_with_the_topic_does_not_count_against_national_benefits(self):
        index = gov.GovIndex([*(item(f"{c} 안내", c, "시군구") for c in CITIES), item("월세 지원")])
        for said in ("서울시 월세", "포항시 월세", "서울특별시 월세", "경기도 월세"):
            with self.subTest(said=said):
                self.assertEqual([round(cover, 2) for i, (_, cover) in index.scores(said).items() if index.items[i]["name"] == "월세 지원"], [1.0])


if __name__ == "__main__":
    unittest.main()
