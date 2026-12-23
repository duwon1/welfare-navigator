"""LLM 호출 (Google Gemini).

- 키는 환경 변수(PC에서는 .env)에서 읽는다.
- 무료 한도를 아끼려고 가벼운 모델만 쓴다. 하루 한도와 붐비는 정도가 모델마다 달라서, 같은 키로 둘을 차례로 쓴다.
- 키가 없거나 두 모델이 모두 실패하면 LLMUnavailable → 챗봇은 나중에 다시 시도해 달라고 안내한다.
"""
import json
import logging
import os
import time
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)
MAX_OUTPUT_TOKENS = 400
TIMEOUT = 20               # 초. 늦으면 기다리지 않고 다음 AI로 넘어간다
RESTS = (0, 1, 2)          # 초. 두 모델이 모두 붐비면 조금 쉬었다 다시 부른다
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class LLMUnavailable(Exception):
    """모든 호출이 실패했거나 사용할 키가 없을 때 발생."""


def read_json(text: str) -> dict:
    """AI가 돌려준 글에서 JSON 객체를 꺼낸다. 없으면 ValueError."""
    reply = json.loads(text[text.index("{"):text.rindex("}") + 1])
    if not isinstance(reply, dict):
        raise ValueError("객체가 아님")
    return reply


def _call_gemini(api_key: str, model: str, messages: list[dict], max_tokens: int, schema: dict | None) -> tuple[str, int]:
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                for m in messages if m["role"] != "system"]
    config = {"maxOutputTokens": max_tokens}
    if schema:                                             # 정해진 모양의 JSON만 나오게 강제한다
        config["responseFormat"] = {"text": {"mimeType": "APPLICATION_JSON", "schema": schema}}
    body = {"contents": contents, "generationConfig": config}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    req = urllib.request.Request(
        GEMINI_URL.format(model=model), data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        data = json.load(resp)
    parts = data["candidates"][0]["content"]["parts"]
    text = "".join(p.get("text", "") for p in parts)
    if not text:
        raise RuntimeError("빈 응답")
    if data["candidates"][0].get("finishReason") == "MAX_TOKENS":      # 중간에 끊긴 답은 실패로 보고 다음 모델에 묻는다
        raise RuntimeError("잘린 응답")
    return text, int(data.get("usageMetadata", {}).get("totalTokenCount", 0))


def _reason(error: Exception) -> str:
    """종류와 상태 번호만. 오류 문구에는 키 값이 섞일 수 있다"""
    return f"{type(error).__name__} {getattr(error, 'code', '')}".strip()


def chat(messages: list[dict], max_tokens: int = MAX_OUTPUT_TOKENS, schema: dict | None = None, slow: set[str] | None = None) -> tuple[str, int, str]:
    """(답변, 사용 토큰, 사용 모델)을 반환한다. schema를 주면 그 모양의 JSON을 받는다.
    slow: 이번 메시지에서 시간이 초과된 모델. 여기에 더하고, 여기 있는 모델은 다시 기다리지 않는다."""
    key = os.getenv("GEMINI_API_KEY", "").strip()
    models = [m for m in (os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite"), os.getenv("GEMINI_MODEL_2", "gemini-3.1-flash-lite")) if m]
    if not key:
        raise LLMUnavailable("Gemini API 키가 없습니다.")

    slow = set() if slow is None else slow
    models = [m for m in models if m not in slow] or models
    last_error = None
    for rest in RESTS:
        if rest and models:
            time.sleep(rest)
        for model in list(models):
            try:
                text, tokens = _call_gemini(key, model, messages, max_tokens, schema)
                return text, tokens, model
            except Exception as e:
                last_error = e
                logger.warning("AI 실패: %s %s", model, _reason(e))
                if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError):
                    slow.add(model)
                code = getattr(e, "code", None)
                if not (isinstance(code, int) and code >= 500):      # 붐빈 것(5xx)만 다시 부른다. 한도 초과(429), 잘못된 키, 시간 초과는 다시 불러도 같다
                    models.remove(model)
    raise LLMUnavailable(_reason(last_error))
