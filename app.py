"""웹 서버. PC에서 실행: python app.py → http://127.0.0.1:5000   (공개 주소는 Vercel이 app 을 불러 쓴다)

키는 환경 변수(PC에서는 .env)에서만 읽는다. 사이트에는 키를 넣는 곳이 없다.
"""
import os
import threading
import time
from collections import defaultdict, deque
from urllib.parse import unquote

from dotenv import load_dotenv
from flask import Flask, jsonify, render_template, request

load_dotenv()

import chatbot  # noqa: E402  (.env를 먼저 읽은 뒤 불러온다)
import conditions  # noqa: E402
import fetch_data  # noqa: E402
import gov  # noqa: E402
import limits  # noqa: E402

app = Flask(__name__)
app.jinja_env.policies["json.dumps_kwargs"] = {"sort_keys": False}   # 화면에 조건 이름을 정한 순서대로 보낸다
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024   # 이보다 큰 요청은 읽지 않고 거절한다
# 화면이 쓰는 이름들
PAGE_CONFIG = {"targets": conditions.TARGETS, "statuses": {k: v[1] for k, v in conditions.STATUS.items()}, "sido": sorted(conditions.SIDO)}
total_tokens = 0
_token_lock = threading.Lock()

# 한 사용자가 토큰을 다 쓰지 못하게 1분당 요청 수를 제한한다
RATE_LIMIT = 20
RATE_WINDOW_SECONDS = 60
_recent: dict[str, deque] = defaultdict(deque)


def _rate_limited(ip: str) -> bool:
    now = time.time()
    q = _recent[ip]
    while q and now - q[0] > RATE_WINDOW_SECONDS:
        q.popleft()
    if len(q) >= RATE_LIMIT:
        return True
    q.append(now)
    if len(_recent) > 1000:                     # 오래 켜 둬도 접속자 기록이 끝없이 쌓이지 않게 비운 것은 지운다
        for k in [k for k, v in _recent.items() if not v or now - v[-1] > RATE_WINDOW_SECONDS]:
            _recent.pop(k, None)
    return False


def _client_ip() -> str:
    """접속자 IP. Vercel은 X-Forwarded-For를 실제 IP로 덮어써서 위조할 수 없다. PC에서는 이 값을 믿지 않는다."""
    if limits.is_public():
        return request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or "unknown"
    return request.remote_addr or "unknown"


@app.after_request
def _keep_out_of_search(response):
    response.headers["X-Robots-Tag"] = "noindex"
    return response


@app.get("/robots.txt")
def robots():
    return "User-agent: *\nDisallow: /\n", {"Content-Type": "text/plain; charset=utf-8"}


@app.get("/")
def index():
    data_date = chatbot._gov.collected_at[:10] if chatbot._gov else ""
    return render_template("index.html", public=limits.is_public(), data_date=data_date, config=PAGE_CONFIG)


@app.post("/api/chat")
def chat():
    global total_tokens
    if _rate_limited(_client_ip()):
        return jsonify({"error": "요청이 너무 많아요. 잠시 후 다시 시도해 주세요."}), 429

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "잘못된 요청입니다."}), 400
    ai_open = limits.ai_allowed(unquote(request.headers.get("X-Demo-Code", "")))
    result = {**chatbot.turn(data, use_ai=ai_open), "ai_open": ai_open}
    with _token_lock:
        total_tokens += result.get("tokens", 0)
        if not limits.is_public():
            result["total_tokens"] = total_tokens
    return jsonify(result)


def start() -> None:
    """PC에서 켠다. 깃허브가 매일 받아 두는 혜택 자료를 가져온 뒤 서버를 시작한다."""
    limits.run_locally()
    if not (os.getenv("GROQ_API_KEY", "").strip() or os.getenv("GEMINI_API_KEY", "").strip()):
        print("[오류] AI 키가 없습니다. .env.example 을 .env 로 복사해 GROQ_API_KEY 또는 GEMINI_API_KEY 를 넣어 주세요.")
        return
    if fetch_data.main() == 0:
        chatbot._gov = gov.load_index()
    if not chatbot._gov:
        print("[오류] 혜택 자료를 받지 못했습니다. 인터넷 연결을 확인하고 다시 실행해 주세요.")
        return
    print(f"혜택 {chatbot._gov.n:,}건 (기준일 {chatbot._gov.collected_at[:10]})")
    app.run(host="127.0.0.1", port=5000)


if __name__ == "__main__":
    start()
