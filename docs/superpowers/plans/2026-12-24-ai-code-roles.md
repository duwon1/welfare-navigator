# AI와 코드의 역할 나누기 구현 계획

> 만들 때의 기록이다. 여섯 작업의 구현을 마쳤다(2026-12-24). 시험은 다 치르지 못하고 배포했고, 2026-12-28에 공개 문제로 쟀다. 까닭과 결과는 [결정 기록 5번과 7번](../../decisions.md)에 있다.

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. 작업 폴더 `E:\wn-income`, 브랜치 `feat/income-talk`. push·PR·배포는 하지 않는다.

**Goal:** 뜻을 읽는 일은 AI 파일 다섯 개에만, 고정된 계산과 검사는 나머지 파일에만 두고, 낱말 규칙과 예외 처리를 코드에서 모두 없앤다.

**Architecture:** `understand` `picker` `confirm` `answer` `reader`만 AI 지시문을 가진다. `reader`는 하루 한 번 혜택 글을 읽어 `data/readings.json`에 남기고, `facts`가 그 값을 검사해 `gov.load_index`에서 혜택마다 `facts`로 붙인다. 나머지 코드는 `facts`와 공공데이터의 칸만 본다.

**Tech Stack:** Python 3.12, Flask, unittest, 바닐라 JS, GitHub Actions. 새 라이브러리 없음.

**Spec:** [2026-12-24-ai-code-roles-design.md](../specs/2026-12-24-ai-code-roles-design.md)

## Global Constraints
- 무료 Gemini 3.5·3.1 Flash-Lite만 쓴다. 시험은 push 승인을 받은 뒤 GitHub Actions에서만 돌린다.
- AI가 읽은 값으로 혜택을 빼지 않는다. 받을 수 있다고 단정하지 않는다. 자료에 없는 숫자를 말하지 않는다.
- 한글 낱말로 뜻을 짐작하는 규칙, 예외 목록을 코드에 두지 않는다.
- 커밋 메시지에 AI 모델 이름을 적지 않는다.

## Review Focus
- 읽은 값이 아직 없는 혜택(파일이 없거나 새 혜택): 금액, 접수 끝남, 지역 표시 없이 그대로 나온다.
- 브라우저에 남은 옛 상태(`life`, `topic_from`이 없음): 오류 없이 빈 값으로 본다.
- 직전 질문과 상관없는 되물음("나이는 왜 물어보세요?"): 질문이 사라지지 않는다.
- AI가 칸의 모양을 어긴 답(목록 대신 글자, 없는 번호): 그 칸만 버린다.
- 매일 작업에서 AI 한도가 끝남: 읽은 데까지 저장하고 공공데이터 갱신과 배포는 그대로 된다.

## Tasks

### Task 1: 알아듣기 (`understand.py`, `conditions.py`, `questions.py`, `chatbot.py`, `app.py`, `static/chat.js`)
**Produces:** 상태에 `life: "birth"|"child"|""`, `topic_from: 상황 이름|""`. `understand.Update(state, intent, dropped, tokens, place, skip: bool, removed: list[str])`, `intent`는 `search|detail|more|other|unclear`. `understand.resolve_region(index, value: dict, ) -> [시도, 시군구]|None`은 목록에 정확히 있는 것만 받는다. `gov.GovIndex.cities: set[(시도, 시군구)]`.
- [ ] 실패하는 테스트: 지역(정식 이름이 목록에 있을 때만, "모름"이면 되묻기), 태어난 해(코드가 두 나이로 계산), `topic: null`, `topic_from`(상황을 거두면 주제도), `need`(AI가 쓴 한 문장, 지어낸 숫자가 있으면 한 말 그대로), `life`, 더 보기, 넘어가기, 질문과 조건을 함께 말함, 말로 뺀 조건은 다시 묻지 않음
- [ ] 구현하고 `contradicts`, `SITUATION_TOPICS`, `places_in`, `_CHILD_RE`, `_BIRTH_RE`, `DONT_KNOW_RE`, `MORE_RE`, `_was_answered`, `_taken_back`을 지운다. 화면의 같은 규칙도 지우고 ×로 지운 조건은 `skipped`에 넣는다
- [ ] 전체 테스트, 커밋

### Task 2: 말하기 (`confirm.py`, `answer.py`, `chatbot.py`, `picker.py`)
**Produces:** `confirm.Checked.care: str`(공감 한 문장), `answer.reply(items, chat, message) -> (글, 토큰)`. `picker`에서 `PROMISE_RE`, `AMOUNT_RE`, `is_safe`, `mentions_others`를 지운다.
- [ ] 실패하는 테스트: 공감 문장에 숫자·물음표·후보 이름이 있거나 80자를 넘으면 그 문장만 뺀다. 답은 코드의 문장으로 끝난다. 자격을 묻는 말에는 대상 글을 붙인 고정 문장. 인용이 원문에 없으면 안내 문장, 답에 인용에 없는 숫자가 있으면 인용을 보여 준다
- [ ] 구현, 전체 테스트, 커밋

### Task 3: 미리 읽기 (`reader.py`, `facts.py`, `collect.py`, `fetch_data.py`, `refresh-data.yml`)
**Produces:** `reader.read(items, chat) -> dict[id, 기록]`, `reader.key(item) -> str`(글과 지시문이 바뀌면 달라진다), `reader.main()`(하루 300번까지, 읽은 데까지 저장). `facts.check(item, 기록, cities) -> {"amount", "closed_on", "stopped", "income": (over, up_to)|None, "area": [시도, 시군구]|"other"|None, "say": [..], "same": id|None}`.
- [ ] 실패하는 테스트: 칸마다 검사, 순서(전국 → 많이 찾는 것), 바뀐 글만 다시 읽기, 한도에서 멈추고 저장, 파일이 없어도 배포
- [ ] 구현(내용과 대상은 1,000자까지 받고 글자 검색은 앞 300자), 전체 테스트, 커밋

### Task 4: 카드·찾기에서 낱말 규칙 모두 지우기 (`cards.py`, `gov.py`, `candidates.py`, `conditions.py`, `confirm.py`)
**Consumes:** Task 3의 `item["facts"]`.
- [ ] 실패하는 테스트: 카드의 금액과 접수 끝남은 `facts`에서만 나온다. 지방공기업·재단·교육청의 지역은 `facts["area"]`. 소득 상한은 `facts["income"]`을 먼저 본다. 후보는 두 순서만 합친다. 찾는 말로 걸린다. 같은 혜택은 하나로 합치고 조회수를 더한다
- [ ] `policy_words.txt`, `TABLE`, `SAFETY_NET`, `_popular`, `RARE`, `_FILLER`, `ORG_PLACES`, `plain_name`, `BASIC_LIMITS`, `cards.py`의 규칙 모두 삭제. 전체 테스트, 커밋

### Task 5: 섞이지 않게 지키는 테스트, 주민번호 (`tests/test_roles.py`, `privacy.py`)
- [ ] 코드 파일의 글자 규칙에 한글 낱말이 있으면 실패, AI 지시문이 다섯 파일 밖에 있으면 실패. 주민번호는 전각 숫자와 사이 빈칸까지
- [ ] 전체 테스트, 커밋

### Task 6: 시험 준비 (`eval/`)
- [ ] 새 표본(돈 150개, 칸마다 80개, 짝 100쌍), 알아듣기 새 문장 60개, 혜택 질문 40개를 결과를 보기 전에 정한다. 시험용 실행 파일. push 승인 요청
