# 1단계: 공개 배포 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 지금의 복지 혜택 챗봇을 누구나 접속할 수 있는 주소로 올린다. 대화 방식은 바꾸지 않는다.

**Architecture:** Flask 앱 하나가 화면과 API를 모두 맡는다. 공공데이터는 Render가 빌드할 때 받아 파일로 넣고, 서버는 읽기만 한다. 하루 한 번 GitHub Actions가 재배포를 일으켜 데이터를 새로 받는다.

**Tech Stack:** Python 3.12, Flask, gunicorn, Render(무료), GitHub Actions, unittest

**Spec:** `docs/superpowers/specs/2026-12-22-guided-chat-design.md` (이 계획은 8번과 10번의 1단계)

## Global Constraints

- gunicorn 워커 1개, 스레드 여러 개. `python app.py`로 PC에서 켜는 방식과 그때의 하루 1회 갱신은 그대로 둔다.
- 데이터 받기가 실패하면 배포가 실패하고 이전 버전이 계속 돌아야 한다.
- 서버 전체 메모리는 512MB의 80%인 **409MB 이하**. Render 무료는 0.1 CPU / 512MB(공식 문서에서 2026-12-22 확인).
- 색인을 줄인 뒤에도 검색 결과(순서, `_score`, `_cov`)는 줄이기 전과 같아야 한다.
- 1분 20회 제한 유지. AI를 쓰는 대화는 하루 총 **300회**, 넘으면 AI 없이 검색 결과를 보여 준다.
- 대화 내용, 조건, 키 값을 로그에 남기지 않는다.
- 안내 문구(그대로 사용): `입력한 내용은 AI 업체로 전송됩니다. 주민등록번호 같은 개인정보는 넣지 마세요.`
- 키 입력, Render 계정 작업은 작성자가 한다. push, PR, 병합은 작성자 승인 뒤에 한다.
- 커밋 작성자는 `duwon1 <139448976+duwon1@users.noreply.github.com>`(저장소에 설정됨).

## Review Focus

1. 요청에 가짜 `X-Forwarded-For`를 붙인 사람 → 횟수 제한을 피할 수 없어야 한다. (Task 3, 6)
2. 한 대화에서 AI를 두 번 부르는 중에 300회가 차는 경우 → 1회로 세고, 답은 끝까지 나와야 한다. (Task 4)
3. 정부24는 받았는데 복지로만 실패한 빌드 → 5천여 건이 빠진 채 배포되면 안 된다. (Task 2)
4. 전화번호나 금액을 적은 사람 → 주민등록번호로 잘못 가려지면 안 된다. (Task 4)
5. 데이터 파일 없이 켜진 서버 → 정상인 척하지 않고 상태 확인에서 실패해야 한다. (Task 3)

## 파일 구성

| 파일 | 하는 일 |
|---|---|
| `gov.py` (수정) | 색인을 작은 배열로 저장 |
| `tools/measure_index.py` (새로) | 메모리·속도 측정, 결과 저장 |
| `collect.py` (수정) | `--strict`: 일부라도 못 받으면 실패 |
| `app.py` (수정) | 실제 IP, 요청 크기 제한, 상태 확인 주소, 데이터 기준일 |
| `quota.py` (새로) | 하루 AI 사용 횟수 |
| `privacy.py` (새로) | 주민등록번호 가리기 |
| `chatbot.py` (수정) | 위 둘을 연결 |
| `templates/index.html`, `static/style.css` (수정) | 안내 문구, 기준일 |
| `render.yaml`, `.github/workflows/refresh-data.yml` (새로) | 배포, 하루 한 번 갱신 |

**준비:** `docs/guided-chat-design`에서 `feat/deploy-render` 브랜치를 만든다. `py -3.12 -m venv .venv` 후 `.venv/Scripts/python -m pip install -r requirements.txt`. 아래 `python`은 모두 `.venv/Scripts/python`이다. 시작 전에 `python -m unittest discover -s tests`가 44개 모두 통과하는지 확인한다.

---

### Task 1: 검색 색인 메모리 줄이기

**Files:** Modify `gov.py` · Create `tools/measure_index.py`, `tests/test_gov_index.py`

**Interfaces:**
- Produces: `GovIndex.postings: dict[str, tuple[array, array]]` — 혜택 번호 `array('I')`, 글자 수 `array('H')`. `doc_len`은 `array('I')`. `GovIndex(items, collected_at)`와 `search(query, top_k)`의 모양은 그대로.

- [ ] **Step 1: 측정 도구 작성.** `python tools/measure_index.py --gov-dir <gov.py가 있는 폴더> --out <json>`. 시드 1로 16,000건을 만들고(필드 길이: 이름 18, 요약 70, 대상 180, 내용 180, 신청방법 40자. 70%는 시군구, 나머지는 중앙행정기관), 만드는 시간, 프로세스 메모리(MB), 검색 시간 중앙값을 출력한다. 시드로 만든 질문 200개의 상위 10개 `[id, _score, _cov]`를 `--out`에 저장한다. 메모리는 Windows에서는 `GetProcessMemoryInfo`, Linux에서는 `/proc/self/status`의 `VmRSS`로 읽는다.
- [ ] **Step 2: 바꾸기 전 값 저장.** `python tools/measure_index.py --gov-dir . --out before.json`. 예상: 약 320MB. `before.json`은 커밋하지 않는다.
- [ ] **Step 3: 실패하는 테스트 작성**

```python
class CompactIndexTests(unittest.TestCase):
    def setUp(self):
        self.g = gov.GovIndex([item("1", "청년 월세 지원"), item("2", "월세 월세 대출")], "2026-12-22")

    def test_postings_are_compact_arrays(self):
        ids, tfs = self.g.postings["월세"]
        self.assertEqual((ids.typecode, tfs.typecode), ("I", "H"))
        self.assertEqual(list(ids), [0, 1])
        self.assertEqual(list(tfs), [3, 6])       # 이름은 3배로 센다

    def test_search_still_ranks_and_scores(self):
        top = self.g.search("월세", 2)
        self.assertEqual({t["id"] for t in top}, {"1", "2"})
        self.assertTrue(all(t["_cov"] == 1.0 for t in top))
```

`item(id, name)`은 다른 글자 필드를 빈 문자열로, `org`는 `보건복지부`, `org_type`은 `중앙행정기관`, `views`는 0으로 채우는 테스트용 함수다.

- [ ] **Step 4:** `python -m unittest tests.test_gov_index -v` → 첫 테스트가 FAIL.
- [ ] **Step 5: `gov.py` 수정.** 색인을 만들 때부터 배열에 바로 넣는다(튜플 목록을 만든 뒤 바꾸면 최고 메모리가 줄지 않는다). `idf`와 `search`의 반복문을 새 모양에 맞춘다. 계산식은 건드리지 않는다.
- [ ] **Step 6: 결과가 같은지 확인.** 전체 테스트 PASS. `python tools/measure_index.py --gov-dir . --out after.json` 후 `cmp before.json after.json` → 차이 없음. 메모리 200MB 이하. 넘으면 멈추고 보고한다.
- [ ] **Step 7: 커밋** `perf: 검색 색인을 배열로 저장해 메모리 줄이기` (본문에 전후 숫자)

### Task 2: 빌드용 데이터 받기

**Files:** Modify `collect.py` · Create `tests/test_collect.py`

**Interfaces:**
- Produces: `collect.run(key, log=print, progress=None, strict=False) -> bool`, `python collect.py --strict`(못 받으면 종료 코드 1). `strict=False`는 지금과 똑같이 동작한다.

- [ ] **Step 1: 실패하는 테스트 작성** (`fetch_page`와 `collect_bokjiro`는 mock, 저장 경로는 임시 폴더)

```python
def test_strict_fails_when_bokjiro_fails(self):      # collect_bokjiro가 RuntimeError
    self.assertFalse(self.run_collect(strict=True))
def test_default_still_tolerates_bokjiro_failure(self):
    self.assertTrue(self.run_collect(strict=False))
def test_strict_fails_when_gov24_is_cut_short(self): # totalCount 1000, 실제 899건
    self.assertFalse(self.run_collect(strict=True))
def test_strict_passes_with_full_data(self):         # totalCount 1000, 실제 1000건, 복지로 1건 이상
    self.assertTrue(self.run_collect(strict=True))
```

- [ ] **Step 2:** `python -m unittest tests.test_collect -v` → `strict` 인자가 없어 FAIL.
- [ ] **Step 3: 구현.** `strict`이면 정부24가 `totalCount`의 90% 미만이거나 복지로가 실패·0건일 때 `False`. 오류 문구에 키나 요청 주소를 넣지 않는다. `main()`은 `--strict`를 `run`에 넘긴다.
- [ ] **Step 4:** 전체 테스트 PASS.
- [ ] **Step 5: 커밋** `feat: 데이터를 다 못 받으면 빌드를 실패시키는 --strict 추가`

### Task 3: 공개 서버 준비

**Files:** Modify `app.py`, `templates/index.html`, `static/style.css` · Test `tests/test_app.py`

**Interfaces:**
- Produces: `GET /healthz` → 데이터가 있으면 200 `{"ok": true, "count": <건수>}`, 없으면 503 `{"ok": false}`. 환경 변수 `TRUSTED_PROXY_HOPS`(기본 `0`). `server.make_app_proxy_aware(app, hops: int) -> None`.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_health_fails_without_public_data(self):       # chatbot._gov = None
    self.assertEqual(self.client.get("/healthz").status_code, 503)
def test_health_reports_count(self):                   # chatbot._gov = FakeIndex(0)
    self.assertEqual(self.client.get("/healthz").get_json(), {"ok": True, "count": 15777})
def test_forged_forwarded_header_is_ignored_by_default(self):
    # hops=0, 요청마다 다른 X-Forwarded-For로 21번 → 마지막은 429
    self.assertEqual(self.codes(hops=0, forged=True)[-1], 429)
def test_forged_prefix_is_ignored_behind_proxy(self):
    # hops=1, "가짜{i}, 203.0.113.7"로 21번 → 마지막은 429
    self.assertEqual(self.codes(hops=1, forged=True)[-1], 429)
def test_different_visitors_do_not_share_the_limit(self):
    # hops=1, 서로 다른 맨 끝 IP 21개 → 모두 200
    self.assertEqual(set(self.codes(hops=1, forged=False)), {200})
def test_huge_request_is_rejected(self):               # 본문 70,000바이트
    self.assertEqual(self.client.post("/api/chat", data=b"x" * 70000, content_type="application/json").status_code, 413)
def test_page_shows_privacy_notice_and_data_date(self): # 기준일이 오늘인 FakeIndex
    html = self.client.get("/").get_data(as_text=True)
    self.assertIn("입력한 내용은 AI 업체로 전송됩니다. 주민등록번호 같은 개인정보는 넣지 마세요.", html)
    self.assertIn("데이터 기준일 " + datetime.now().strftime("%Y-%m-%d"), html)
```

`codes`는 `chatbot.answer`를 mock하고 `server._recent`를 비운 뒤 21번 요청해 상태 코드 목록을 돌려준다. 끝나면 `app.wsgi_app`과 `_gov`를 되돌린다.

- [ ] **Step 2:** `python -m unittest tests.test_app -v` → 새 테스트 FAIL.
- [ ] **Step 3: 구현.** `werkzeug.middleware.proxy_fix.ProxyFix(x_for=hops)`를 `hops > 0`일 때만 씌운다. `MAX_CONTENT_LENGTH`는 64KB. 데이터가 없으면 기준일 줄을 숨긴다. 안내 문구는 입력창 바로 아래에 둔다.
- [ ] **Step 4:** 전체 테스트 PASS. `python app.py`로 켜서(키가 있을 때) 375px 폭에서 안내 문구가 넘치지 않는지 화면으로 확인한다.
- [ ] **Step 5: 커밋** `feat: 공개 서버용 IP 처리, 상태 확인, 개인정보 안내`

### Task 4: AI 하루 300회와 주민등록번호 가리기

**Files:** Create `quota.py`, `privacy.py`, `tests/test_limits.py` · Modify `chatbot.py`

**Interfaces:**
- Produces: `quota.take(now: datetime | None = None) -> bool` — 오늘(한국 시간) 횟수가 남았으면 1을 쓰고 `True`. 한도는 `AI_DAILY_LIMIT`(기본 300). `quota.reset()`은 테스트용. `privacy.mask(text: str) -> str`.

- [ ] **Step 1: 실패하는 테스트 작성**

```python
def test_301st_is_refused(self):
    self.assertEqual([quota.take() for _ in range(301)].count(True), 300)
def test_resets_at_korean_midnight(self):          # AI_DAILY_LIMIT=1
    self.assertTrue(quota.take(datetime(2026, 12, 22, 14, 59, tzinfo=timezone.utc)))
    self.assertFalse(quota.take(datetime(2026, 12, 22, 14, 59, tzinfo=timezone.utc)))
    self.assertTrue(quota.take(datetime(2026, 12, 22, 15, 0, tzinfo=timezone.utc)))
def test_one_turn_with_two_ai_calls_counts_once(self):  # AI_DAILY_LIMIT=1, 보조 선택 뒤 답변까지
    self.assertEqual(chatbot.answer(PICK_QUESTION, [])["mode"], "ai")
def test_over_limit_still_shows_results(self):     # AI_DAILY_LIMIT=0
    with mock.patch.object(chatbot.llm, "chat") as chat:
        self.assertEqual(chatbot.answer("월세 지원 알려줘", [])["mode"], "search-only")
    chat.assert_not_called()
def test_mask(self):
    for raw in ("900101-1234567", "9001011234567", "900101 - 1234567"):
        self.assertEqual(privacy.mask(f"제 번호는 {raw} 예요"), "제 번호는 [가린 번호] 예요")
    for ok in ("010-1234-5678", "월 1234567원", "2026-12-22", "28살"):
        self.assertEqual(privacy.mask(ok), ok)
def test_ai_never_receives_resident_number(self):  # 질문과 history 양쪽에 넣고 llm.chat에 간 messages 검사
    self.assertNotIn("1234567", str(chat.call_args))
```

`PICK_QUESTION`은 기존 `test_llm_pick_when_keywords_miss`의 질문을 쓴다.

- [ ] **Step 2:** `python -m unittest tests.test_limits -v` → 모듈이 없어 FAIL.
- [ ] **Step 3: 구현.** `quota`는 잠금(lock)으로 보호한다. `answer()`는 시작할 때 질문과 history를 `mask`하고, 그 대화에서 AI가 처음 필요할 때 한 번만 `take()`를 부른다. `False`면 `LLMUnavailable`과 같은 길로 보낸다. 정규식은 앞뒤에 다른 숫자가 없는 6자리 + 7자리이고 뒤 첫 숫자가 1~8인 것.
- [ ] **Step 4:** 전체 테스트 PASS.
- [ ] **Step 5: 커밋** `feat: AI 하루 사용 횟수 제한과 주민등록번호 가리기`

### Task 5: 배포 설정과 README

**Files:** Create `render.yaml`, `.github/workflows/refresh-data.yml` · Modify `requirements.txt`, `.env.example`, `README.md`

**Interfaces:**
- Consumes: `python collect.py --strict`, `/healthz`, `TRUSTED_PROXY_HOPS`, `AI_DAILY_LIMIT`.
- Produces: GitHub secret 이름 `RENDER_DEPLOY_HOOK_URL`.

- [ ] **Step 1: `requirements.txt`를 테스트한 버전으로 고정**(`==`)하고 `gunicorn==<최신 정식 버전>; sys_platform != "win32"`를 더한다. 매일 다시 빌드하므로 버전이 저절로 바뀌면 안 된다.
- [ ] **Step 2: `render.yaml` 작성**

```yaml
services:
  - type: web
    name: bokji-finder
    runtime: python
    plan: free
    region: singapore
    branch: main
    buildCommand: pip install -r requirements.txt && python collect.py --strict
    startCommand: gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 180
    healthCheckPath: /healthz
    autoDeployTrigger: commit
    envVars:
      - { key: PYTHON_VERSION, value: 3.12.10 }
      - { key: TRUSTED_PROXY_HOPS, value: "0" }   # Task 6에서 실제 값을 확인해 바꾼다
      - { key: DATA_GO_KR_KEY, sync: false }
      - { key: GROQ_API_KEY, sync: false }
      - { key: GEMINI_API_KEY, sync: false }
```

- [ ] **Step 3: `refresh-data.yml` 작성.** `workflow_dispatch`와 cron `17 20 * * *`(한국 05:17). secret을 환경 변수로 받아 비어 있으면 안내만 출력하고 성공으로 끝낸다. 있으면 `curl -fsS -o /dev/null -X POST "$HOOK"`. `permissions: {}`.
- [ ] **Step 4: README 수정.** 배포 방법, 새 환경 변수, 하루 300회, 데이터 갱신 방식(PC와 배포의 차이), 테스트 개수. 접속 주소는 Task 6에서 넣는다.
- [ ] **Step 5: 확인.** 새 가상환경에 `requirements.txt`를 설치해 전체 테스트 PASS. WSL Ubuntu가 있으면 `render.yaml`의 시작 명령으로 켜서 `/healthz`가 응답하는지(데이터가 없으면 503) 본다. 없으면 건너뛰고 Task 6에서 확인한다고 보고한다.
- [ ] **Step 6: 커밋** `feat: Render 배포 설정과 하루 한 번 데이터 갱신`

### Task 6: 배포하고 확인하기 (작성자와 함께)

- [ ] **Step 1: 승인받기.** 변경 목록을 보여 주고 push, PR, 병합을 각각 작성자 승인 뒤에 한다.
- [ ] **Step 2: 작성자가 할 일.** Render 결제 설정에서 빌드 초과 사용 한도(spend limit)를 0으로 둔다(초과하면 요금이 청구될 수 있다). Blueprint로 저장소를 연결하고 키를 입력한다. **AI 키는 결제가 연결되지 않은 것을 쓴다.**
- [ ] **Step 3: 빌드 기록 확인.** 정부24와 복지로가 모두 받아졌는지 본다. 해외에서 막혀 실패하면 여기서 멈추고, 스펙 8번의 대안(PC에서 받은 파일을 GitHub Release로 전달)을 따로 계획한다.
- [ ] **Step 4: 실제 IP 단계 수 확인.** Render에서 시작 명령에 `--access-logformat '%({x-forwarded-for}i)s'`를 잠시 붙이고, 작성자 PC에서 `X-Forwarded-For: 1.2.3.4`를 넣어 한 번 요청한다. 기록에서 작성자의 실제 IP가 **뒤에서 몇 번째**인지가 `TRUSTED_PROXY_HOPS` 값이다. `render.yaml`에 반영하고 시작 명령을 되돌린다.
- [ ] **Step 5: 제한 확인.** 매번 다른 가짜 `X-Forwarded-For`로 빈 질문(`{"message": ""}`, AI를 쓰지 않음)을 21번 보내면 마지막이 429. 바로 휴대폰 데이터 통신으로 접속하면 정상.
- [ ] **Step 6: 실제로 써보기.** 공개 주소에서 PC와 휴대폰으로 질문 3개, Render 화면에서 메모리 409MB 이하, 15분 뒤 다시 접속해 켜지는 시간 측정.
- [ ] **Step 7: 하루 갱신 연결.** 작성자가 Deploy Hook 주소를 GitHub secret `RENDER_DEPLOY_HOOK_URL`에 넣고, 워크플로를 한 번 직접 실행해 재배포와 빌드에 쓴 시간을 확인한다. 한 달치(30회)가 무료 빌드 시간 안에 드는지 계산하고, 넘으면 주 1회로 바꾼다.
- [ ] **Step 8: README에 접속 주소와 측정값**(메모리 전후, 켜지는 시간)을 적는다.

## 이번에 하지 않는 것

조건 거르기, 조건 줄, 이끄는 대화, 샘플 34개 제외, 평가 문제. 모두 2~4단계에서 계획한다.
