"""평가 문제의 원본. 실행하면 extraction.json 과 scenarios.json(정답 제외)을 만든다.

문제는 개선 코드(understand.py)를 만들기 전에 정했다. 결과에 맞춰 고치지 않는다.
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import conditions  # noqa: E402

BUCHEON, SEOUL, SUNGDONG = ["경기도", "부천시"], ["서울특별시", ""], ["서울특별시", "성동구"]
SUWON, BUSAN, INCHEON = ["경기도", "수원시"], ["부산광역시", ""], ["인천광역시", ""]


def st(target="me", region=None, age=None, income=None, **status):
    return {"target": target, "region": region, "age": age, "income": income, "status": status}


# (묶음, 말, 이 말을 듣고 난 뒤의 조건, 듣기 전 조건, 직전에 봇이 물은 것)
EXTRACTION = [
    # 한 번에 말하기
    ("기본", "부천 사는 28살 취준생이야", st(region=BUCHEON, age=[28, 28], job_seeking=True)),
    ("기본", "서울 사는 35살 직장인인데 전세 대출 알아보고 있어요", st(region=SEOUL, age=[35, 35], employee=True)),
    ("기본", "저는 만 19세 대학생이고 등록금이 부담돼요", st(age=[19, 19], college=True)),
    ("기본", "성동구에서 혼자 자취하는데 월세 지원 있나요?", st(region=SUNGDONG, single_household=True)),
    ("기본", "집이 없는 40대인데 임대주택 들어갈 수 있을까요", st(age=[40, 49], no_house=True)),
    ("기본", "수원에서 카페 운영 중인데 대출 지원 받고 싶어요", st(region=SUWON, business=True)),
    ("기본", "퇴사하고 구직 중입니다. 부산이에요", st(region=BUSAN, job_seeking=True)),
    ("기본", "임신했어요. 인천 살아요", st(region=INCHEON, pregnant=True)),
    ("기본", "아이가 셋이라 생활비가 빠듯해요", st(many_children=True)),
    ("기본", "창업 준비하고 있는 서른두 살입니다", st(age=[32, 32], pre_founder=True)),
    ("기본", "지난주에 아기가 태어났어요", st(newborn=True)),
    ("기본", "경기도 사는 20대예요", st(region=["경기도", ""], age=[20, 29])),
    ("기본", "장애인 등록이 되어 있고 부천에 살아요", st(region=BUCHEON, disabled=True)),
    ("기본", "혼자 아이 키우는 엄마예요", st(single_parent=True)),
    ("기본", "국가유공자인데 의료비 지원이 궁금합니다", st(veteran=True)),
    # 누구의 혜택인가
    ("대상", "어머니가 70세이신데 받을 수 있는 게 있을까요?", st("parent", age=[70, 70])),
    ("대상", "아버지가 부산에 사시는데 일자리를 찾고 계세요", st("parent", region=BUSAN, job_seeking=True)),
    ("대상", "우리 딸이 대학생인데 장학금 있나요", st("child", college=True)),
    ("대상", "남편이 최근에 실직해서 일을 구하고 있어요", st("spouse", job_seeking=True)),
    ("대상", "할머니가 혼자 사시는데 85세예요", st("family", age=[85, 85], single_household=True)),
    ("대상", "아들이 고3인데 만 18살이에요. 학비 지원 있나요", st("child", age=[18, 18])),
    # 두 사람이 나오는 말
    ("두 사람", "저는 40살이고 어머니는 70살인데 어머니 혜택이 궁금해요", st("parent", age=[70, 70])),
    ("두 사람", "저는 직장인이고 아내가 임신했는데 아내가 받을 수 있는 거요", st("spouse", pregnant=True)),
    ("두 사람", "아버지는 부산, 저는 부천 사는데 제가 받을 월세 지원 찾아요", st(region=BUCHEON)),
    ("두 사람", "제가 45살이고 아들이 20살인데 아들 취업 지원 알아보고 있어요", st("child", age=[20, 20])),
    ("두 사람", "동생은 대학생인데 저는 서른이고 취업 준비 중이에요. 제 거 찾아주세요", st(age=[30, 30], job_seeking=True)),
    # 고쳐 말하기
    ("고치기", "28살 아니고 38살이에요", st(age=[38, 38]), st(age=[28, 28])),
    ("고치기", "아 부천 말고 인천이요", st(region=INCHEON, age=[28, 28]), st(region=BUCHEON, age=[28, 28])),
    ("고치기", "저 이제 취업해서 직장 다녀요", st(employee=True, job_seeking=False), st(job_seeking=True)),
    ("고치기", "나이는 빼고 찾아줘", st(region=BUCHEON), st(region=BUCHEON, age=[28, 28])),
    ("고치기", "제 거 말고 어머니 걸로 찾아주세요. 68세세요", st("parent", region=BUCHEON, age=[68, 68]),
     st(region=BUCHEON, age=[30, 30], employee=True)),
    ("고치기", "무주택 아니에요. 집 있어요", st(age=[50, 50], no_house=False), st(age=[50, 50], no_house=True)),
    # 봇의 질문에 짧게 답하기
    ("짧은 대답", "28", st(age=[28, 28]), st(), "age"),
    ("짧은 대답", "서른다섯이요", st(age=[35, 35]), st(), "age"),
    ("짧은 대답", "60대", st("parent", age=[60, 69]), st("parent"), "age"),
    ("짧은 대답", "네", st(no_house=True), st(), "no_house"),
    ("짧은 대답", "아니요", st(no_house=False), st(), "no_house"),
    ("짧은 대답", "아뇨 가족이랑 살아요", st(single_household=False), st(), "single_household"),
    ("짧은 대답", "성남", st(region=["경기도", "성남시"]), st(), "region"),
    ("짧은 대답", "학생이에요 대학교 2학년", st(college=True), st(), "work"),
    ("짧은 대답", "회사 다녀요", st(region=BUCHEON, employee=True), st(region=BUCHEON), "work"),
    ("짧은 대답", "네 셋이에요", st(many_children=True), st(), "many_children"),
    # 이어서 말하기 (앞의 조건이 남아야 한다)
    ("이어 말하기", "월세 지원은요?", st(region=BUCHEON, age=[28, 28]), st(region=BUCHEON, age=[28, 28])),
    ("이어 말하기", "아 그리고 저 혼자 살아요", st(region=BUCHEON, single_household=True), st(region=BUCHEON)),
    ("이어 말하기", "그건 어디서 신청해?", st(age=[28, 28], job_seeking=True), st(age=[28, 28], job_seeking=True)),
    ("이어 말하기", "다른 건 없어?", st("parent", age=[70, 70]), st("parent", age=[70, 70])),
    ("이어 말하기", "부산으로 이사했어요", st(region=BUSAN, age=[28, 28]), st(region=SEOUL, age=[28, 28])),
    # 조건이 없는 말 (아무것도 만들어 내면 안 된다)
    ("조건 없음", "받을 수 있는 혜택 알려줘", st()),
    ("조건 없음", "안녕하세요", st()),
    ("조건 없음", "청년 월세 지원이 뭐예요?", st()),
    ("조건 없음", "기초연금은 몇 살부터 받아요?", st()),
    ("조건 없음", "서울시 청년수당이라는 게 있다던데 어떤 제도예요?", st()),
    ("조건 없음", "오늘 날씨 어때", st()),
    ("조건 없음", "전기요금이 너무 많이 나와요", st()),
    ("조건 없음", "한부모 지원금 금액이 얼마인지 궁금해요", st()),
    # 헷갈리는 숫자와 말
    ("헷갈림", "월세가 50만원인데 부담돼요", st()),
    ("헷갈림", "아이가 5살이에요. 어린이집 비용 지원 있나요", st("child", age=[5, 5])),
    ("헷갈림", "10년째 부천에 살고 있어요", st(region=BUCHEON)),
    ("헷갈림", "65세 이상만 되는 건가요? 저는 62세예요", st(age=[62, 62])),
    ("헷갈림", "친구가 서울 사는데 청년수당 받았대요. 저는 부천이에요", st(region=BUCHEON)),
]

# 새 버전은 first로 시작해 봇이 묻는 것만 facts로 답한다. 이전 버전에는 full을 한 번에 준다.
SCENARIOS = [
    ("부천 청년 월세", "월세가 부담돼요", "부천 사는 28살 직장인인데 혼자 살고 집이 없어요. 월세가 부담돼요",
     st(region=BUCHEON, age=[28, 28], employee=True, single_household=True, no_house=True), ["월세", "전세", "주거", "임대주택"]),
    ("부천 취업 준비", "취업 준비 중인데 도움받을 게 있을까요", "부천 사는 26살이고 취업 준비 중인데 도움받을 게 있을까요",
     st(region=BUCHEON, age=[26, 26], job_seeking=True), ["취업", "구직", "직업훈련", "면접"]),
    ("어머니 의료비", "어머니 병원비가 많이 나와요", "부천 사시는 70세 어머니 병원비가 많이 나와요",
     st("parent", region=BUCHEON, age=[70, 70]), ["의료비", "진료비", "노인 건강", "치료비"]),
    ("출산 직후", "아기가 태어났어요", "부천 사는 33살이고 아기가 태어났어요",
     st(region=BUCHEON, age=[33, 33], newborn=True), ["출산", "영아", "양육", "산모"]),
    ("임신 중 의료비", "임신했는데 병원비 지원이 있나요", "서울 성동구 사는 31살인데 임신했어요. 병원비 지원이 있나요",
     st(region=SUNGDONG, age=[31, 31], pregnant=True), ["임신", "임산부", "산전", "진료비"]),
    ("대학 등록금", "등록금이 부담돼요", "부천 사는 21살 대학생인데 등록금이 부담돼요",
     st(region=BUCHEON, age=[21, 21], college=True), ["등록금", "장학금", "학자금"]),
    ("실직한 가장", "회사에서 잘려서 생활비가 걱정이에요", "부산 사는 45살인데 회사에서 잘려서 구직 중이에요. 생활비가 걱정이에요",
     st(region=BUSAN, age=[45, 45], job_seeking=True), ["실업급여", "생계", "긴급", "생활안정"]),
    ("카페 사장 대출", "가게 운영 자금이 필요해요", "수원에서 카페 하는 40살인데 가게 운영 자금이 필요해요",
     st(region=SUWON, age=[40, 40], business=True), ["소상공인 자금", "경영안정", "대출", "보증"]),
    ("예비 창업", "창업하려는데 지원받을 수 있는 거 있어요?", "인천 사는 29살인데 창업을 준비하고 있어요. 지원받을 수 있는 거 있어요?",
     st(region=INCHEON, age=[29, 29], pre_founder=True), ["창업", "예비창업", "청년창업"]),
    ("한부모 양육", "혼자 아이를 키우는데 양육비 지원이 있나요", "부천에서 혼자 아이를 키우는 38살 한부모인데 양육비 지원이 있나요",
     st(region=BUCHEON, age=[38, 38], single_parent=True), ["한부모", "양육비", "아동양육"]),
    ("다자녀 혜택", "아이가 셋인데 뭐가 있을까요", "부천 사는 41살이고 아이가 셋인 다자녀 가구인데 뭐가 있을까요",
     st(region=BUCHEON, age=[41, 41], many_children=True), ["다자녀", "셋째", "자녀"]),
    ("난방비", "겨울 난방비가 너무 많이 나와요", "서울 사는 67살인데 혼자 살아요. 겨울 난방비가 너무 많이 나와요",
     st(region=SEOUL, age=[67, 67], single_household=True), ["난방비", "에너지", "연료비"]),
    ("아버지 일자리", "아버지가 일을 하고 싶어 하세요", "부천 사시는 66세 아버지가 일자리를 찾고 계세요",
     st("parent", region=BUCHEON, age=[66, 66], job_seeking=True), ["노인 일자리", "시니어", "어르신 일자리"]),
    ("청년 저축", "돈을 모으고 싶은데 지원해 주는 게 있나요", "부천 사는 27살 직장인인데 저축하면 지원해 주는 게 있나요",
     st(region=BUCHEON, age=[27, 27], employee=True), ["저축", "자산형성", "통장", "적금"]),
    ("전세 보증금", "전세 보증금 대출을 알아보고 있어요", "서울 사는 32살 직장인이고 무주택인데 전세 보증금 대출을 알아보고 있어요",
     st(region=SEOUL, age=[32, 32], employee=True, no_house=True), ["전세", "보증금", "전세자금대출"]),
    ("아이 돌봄", "아이 맡길 곳이 없어요", "부천 사는 36살 직장인인데 5살 아이 맡길 곳이 없어요",
     st("child", region=BUCHEON, age=[5, 5]), ["아이돌봄", "보육", "어린이집", "돌봄"]),
    ("장애인 이동", "장애인인데 이동할 때 도움을 받고 싶어요", "부천 사는 50살 장애인인데 이동할 때 도움을 받고 싶어요",
     st(region=BUCHEON, age=[50, 50], disabled=True), ["장애인 이동", "교통약자", "활동지원", "장애인 콜택시"]),
    ("치매 걱정", "할머니가 치매인 것 같아요", "부천 사시는 82세 할머니가 치매인 것 같아요",
     st("family", region=BUCHEON, age=[82, 82]), ["치매", "장기요양", "인지"]),
    ("육아휴직", "육아휴직 쓰면 돈이 나오나요", "부천 사는 34살 직장인인데 아기가 태어났어요. 육아휴직 쓰면 돈이 나오나요",
     st(region=BUCHEON, age=[34, 34], employee=True, newborn=True), ["육아휴직", "출산휴가", "육아기"]),
    ("대학생 월세", "자취방 월세가 비싸요", "인천에서 자취하는 22살 대학생이고 집이 없는데 월세가 비싸요",
     st(region=INCHEON, age=[22, 22], college=True, single_household=True, no_house=True), ["월세", "주거", "기숙사"]),
]


def main() -> None:
    def full_state(short):
        state = conditions.clean_state(short)
        return {k: state[k] for k in ("target", "region", "age", "status", "income")}

    cases = []
    for number, (group, message, expected, *rest) in enumerate(EXTRACTION, 1):
        before, asked = (rest + [st(), None][len(rest):])[:2]
        cases.append({"id": f"E{number:02}", "group": group, "message": message, "before": full_state(before), "asked": asked,
                      "expected": full_state(expected)})
    scenarios = [{"id": f"S{n:02}", "title": title, "first": first, "full": full, "facts": full_state(facts), "pool_words": words}
                 for n, (title, first, full, facts, words) in enumerate(SCENARIOS, 1)]
    for name, rows in (("extraction.json", cases), ("scenarios.json", scenarios)):
        (HERE / name).write_text(json.dumps(rows, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(name, len(rows))


if __name__ == "__main__":
    main()
