# 1단계: Vercel 배포 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 지금의 복지 혜택 챗봇을 공개 주소로 올리되, 트래픽과 API 요금이 낭비되지 않게 막는다. 대화 방식은 바꾸지 않는다.

**Architecture:** Flask 앱 전체가 Vercel 함수 하나로 돈다. 공공데이터는 빌드할 때 받아 파일로 넣는다. AI는 체험 코드를 가진 요청만 쓰고, 나머지는 기존의 "검색 결과만" 답변을 받는다.

**Tech Stack:** Python 3.12, Flask, Vercel Hobby, GitHub Actions, unittest

**Spec:** `docs/superpowers/specs/2026-12-22-guided-chat-design.md` (8번과 10번의 1단계)

## Global Constraints

- `python app.py`로 PC에서 켜는 방식과 하루 1회 갱신은 그대로 둔다. PC에서는 체험 코드 없이도 AI를 쓴다.
- 데이터를 일부라도 못 받으면 빌드가 실패해야 한다.
- IP당 1분 20회, AI를 쓰는 대화 하루 50회(`AI_DAILY_LIMIT`), 요청 크기 64KB.
- 대화 내용, 체험 코드, 키 값을 로그와 오류 문구에 남기지 않는다.
- 안내 문구(그대로 사용): `입력한 내용은 AI 업체로 전송됩니다. 주민등록번호 같은 개인정보는 넣지 마세요.`
- 키 입력과 Vercel 계정 작업은 작성자가 한다. push, PR, 병합은 작성자 승인 뒤에 한다.

## Review Focus

1. Vercel에 `DEMO_CODE`를 넣는 것을 잊은 경우 → AI가 모두에게 열리지 않고 닫혀야 한다. (Task 2)
2. 체험 코드가 있는 사람의 AI 답변이 캐시에 남은 경우 → 코드 없는 사람에게 보여도 AI를 새로 부르지 않으므로 허용한다. 반대로 코드 없는 사람의 "검색 결과만" 답이 캐시에 남아 체험자에게 나오면 안 된다. (Task 2)
3. 한 대화에서 AI를 두 번 부르는 중에 하루 한도가 차는 경우 → 1회로 세고 답은 끝까지 나와야 한다. (Task 2)
4. 정부24는 받았는데 복지로만 실패한 빌드 → 배포되면 안 된다. (Task 1)
5. 전화번호나 금액을 적은 사람 → 주민등록번호로 잘못 가려지면 안 된다. (Task 2)

**준비:** `docs/guided-chat-design`에서 `feat/deploy-vercel` 브랜치. `py -3.12 -m venv .venv` 후 의존성 설치. 기존 테스트 44개가 통과하는지 먼저 확인한다.

---

### Task 1: 빌드용 데이터 받기

**Files:** Modify `collect.py` · Create `tests/test_collect.py`

**Interfaces:** Produces `collect.run(key, log=print, progress=None, strict=False) -> bool`, `python collect.py --strict`(실패 시 종료 코드 1)

- [ ] **Step 1: 실패하는 테스트** (`fetch_page`, `collect_bokjiro` mock, 임시 폴더)

```python
def test_strict_fails_when_bokjiro_fails(self):      # RuntimeError
    self.assertFalse(self.run_collect(strict=True))
def test_default_still_tolerates_bokjiro_failure(self):
    self.assertTrue(self.run_collect(strict=False))
def test_strict_fails_when_gov24_is_cut_short(self): # totalCount 1000, 실제 899건
    self.assertFalse(self.run_collect(strict=True))
def test_strict_passes_with_full_data(self):
    self.assertTrue(self.run_collect(strict=True))
```

- [ ] **Step 2:** `python -m unittest tests.test_collect -v` → FAIL
- [ ] **Step 3: 구현.** `strict`이면 정부24가 `totalCount`의 90% 미만이거나 복지로가 실패·0건일 때 `False`.
- [ ] **Step 4:** 전체 테스트 PASS → 커밋 `feat: 데이터를 다 못 받으면 실패하는 --strict 추가`

### Task 2: AI 사용 제한과 개인정보 보호

**Files:** Create `limits.py`, `privacy.py`, `tests/test_limits.py` · Modify `chatbot.py`

**Interfaces:**
- `limits.ai_allowed(code: str) -> bool` — `VERCEL` 환경 변수가 없으면(PC) 항상 `True`. 있으면 `DEMO_CODE`가 비어 있지 않고 `code`와 같을 때만 `True`(`hmac.compare_digest`).
- `limits.take_daily(now: datetime | None = None) -> bool` — 한국 날짜 기준, 한도 `AI_DAILY_LIMIT`(기본 50). `limits.reset()`은 테스트용.
- `privacy.mask(text: str) -> str`
- `chatbot.answer(message, history, keys=None, use_ai=True) -> dict` — `use_ai=False`면 AI를 부르지 않는다.

- [ ] **Step 1: 실패하는 테스트**

```python
def test_public_visitor_needs_the_code(self):        # VERCEL=1, DEMO_CODE=abc
    self.assertEqual([limits.ai_allowed(c) for c in ("abc", "", "abd", "한글")], [True, False, False, False])
def test_missing_demo_code_closes_ai(self):          # VERCEL=1, DEMO_CODE 없음
    self.assertFalse(limits.ai_allowed(""))
def test_local_run_needs_no_code(self):              # VERCEL 없음
    self.assertTrue(limits.ai_allowed(""))
def test_51st_is_refused(self):
    self.assertEqual([limits.take_daily() for _ in range(51)].count(True), 50)
def test_resets_at_korean_midnight(self):            # AI_DAILY_LIMIT=1, UTC 14:59 → 15:00
def test_one_turn_with_two_ai_calls_counts_once(self): # AI_DAILY_LIMIT=1, 보조 선택 뒤 답변까지 "ai"
def test_no_ai_visitor_gets_results_without_ai(self): # use_ai=False → "search-only", llm.chat 호출 0회
def test_search_only_answer_is_not_cached_for_ai_user(self): # use_ai=False 뒤 use_ai=True → "ai"
def test_mask(self):                                 # 900101-1234567, 9001011234567 → [가린 번호]
                                                     # 010-1234-5678, 1234567원, 2026-12-22 → 그대로
def test_ai_never_receives_resident_number(self):    # 질문과 history 양쪽
```

- [ ] **Step 2:** FAIL 확인
- [ ] **Step 3: 구현.** `answer()`는 시작할 때 질문과 history를 가리고, AI가 처음 필요할 때 `take_daily()`를 한 번만 부른다. AI를 못 쓰면 기존 `LLMUnavailable` 길로 보낸다.
- [ ] **Step 4:** 전체 테스트 PASS → 커밋 `feat: 체험 코드, 하루 한도, 주민등록번호 가리기`

### Task 3: 공개 화면과 요청 처리

**Files:** Modify `app.py`, `templates/index.html`, `static/style.css` · Test `tests/test_app.py`

**Interfaces:** 체험 링크는 `https://<주소>/#demo=<코드>`. 브라우저는 코드를 `sessionStorage`에 두고 `X-Demo-Code` 헤더로 보낸 뒤 주소창에서 지운다. `#` 뒤는 서버와 접속 기록에 전달되지 않는다.

- [ ] **Step 1: 실패하는 테스트:** 코드가 `answer(use_ai=...)`로 전달됨 / 코드가 응답에 없음 / `VERCEL`일 때만 `X-Forwarded-For`를 IP로 쓰고 PC에서는 무시 / 서로 다른 IP는 제한을 나눠 쓰지 않음 / 70,000바이트 요청은 413 / 화면에 안내 문구와 기준일 / `robots.txt`와 `X-Robots-Tag: noindex`
- [ ] **Step 2:** FAIL 확인
- [ ] **Step 3: 구현.** 코드 없이 들어온 공개 방문자에게는 입력창 위에 `체험 링크로 들어오면 AI 답변을 볼 수 있어요. 지금은 검색 결과만 보여 드려요.`를 보여 준다. 전체 사용 토큰 표시는 공개 주소에서 숨긴다.
- [ ] **Step 4:** 전체 테스트 PASS, 브라우저에서 PC와 375px 폭 확인 → 커밋 `feat: 체험 링크와 공개 화면 안내`

### Task 4: 배포 설정과 README

**Files:** Create `pyproject.toml`, `.python-version`, `.github/workflows/refresh-data.yml` · Modify `requirements.txt`, `.env.example`, `README.md`

- [ ] **Step 1:** `requirements.txt`를 테스트한 버전으로 고정(`==`). `.python-version`은 `3.12`. `pyproject.toml`은 `[tool.vercel.scripts] build = "python collect.py --strict"`만 둔다.
- [ ] **Step 2:** `refresh-data.yml`: `workflow_dispatch`와 매주 월요일 05:17(한국, cron `17 20 * * 0`). secret `VERCEL_DEPLOY_HOOK_URL`이 비어 있으면 안내만 하고 성공. 있으면 `curl -fsS -o /dev/null -X POST`. `permissions: {}`.
- [ ] **Step 3:** README에 배포 방법, 환경 변수, 제한, 갱신 방식을 적는다.
- [ ] **Step 4:** 새 가상환경에 설치해 전체 테스트 PASS → 커밋 `feat: Vercel 배포 설정과 주 1회 데이터 갱신`

### Task 5: 배포하고 확인하기 (작성자와 함께)

- [ ] 변경 목록을 보여 주고 push, PR, 병합을 승인받는다.
- [ ] 작성자: Vercel Hobby로 저장소 연결, 환경 변수 `DATA_GO_KR_KEY`, `GROQ_API_KEY` 또는 `GEMINI_API_KEY`(결제가 연결되지 않은 키), `DEMO_CODE`(긴 무작위 값) 입력.
- [ ] 빌드 기록에서 데이터 건수를 확인하고, 배포된 화면에 기준일이 나오는지 본다(빌드 때 받은 파일이 함수에 들어갔다는 증거). 공공데이터 API가 막히면 멈추고 스펙 8번의 대안을 계획한다.
- [ ] 작성자: 방화벽에 `/api/chat` IP당 60초 20회 규칙 추가(무료 요금제 표시 확인).
- [ ] 확인: 코드 없이 접속하면 검색 결과만, 체험 링크는 AI 답변, 빈 질문 21번째는 429, 쉬었다가 첫 접속 시간.
- [ ] 작성자: Deploy Hook 주소를 GitHub secret에 넣고 워크플로를 한 번 실행.
- [ ] README에 접속 주소와 측정값을 적는다. 체험 코드는 README에 적지 않고 이력서 링크에만 쓴다.

## 이번에 하지 않는 것

조건 거르기, 이끄는 대화, 샘플 34개 제외, 평가 문제(2~4단계). 색인 메모리 줄이기(첫 접속이 5초를 넘을 때만).
