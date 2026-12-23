"""LLM 호출 (Google Gemini, Groq).

- 키는 환경 변수(PC에서는 .env)에서 읽는다.
- 무료 한도를 아끼려고 가벼운 모델만 쓴다. Gemini의 가벼운 모델 둘을 먼저 쓰고, 둘 다 안 되면 Groq로 넘어간다.
- 쓸 수 있는 키가 하나도 없거나 모두 실패하면 LLMUnavailable → 챗봇은 나중에 다시 시도해 달라고 안내한다.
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
# (부르기 전에 쉬는 초, AI). 한도와 붐비는 정도가 모델마다 달라서, 같은 키로 다른 Gemini 모델을 먼저 부른다.
# 잠깐 붐빈 것이면 조금 뒤 다시 부른다. Groq는 한도가 작고 가끔 정해진 모양을 어겨서 마지막에 쓴다
ORDER = ((0, "gemini"), (0, "gemini2"), (1, "gemini"), (0, "gemini2"), (0, "groq"), (2, "gemini"), (0, "gemini2"), (0, "groq"))
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class LLMUnavailable(Exception):
    """모든 호출이 실패했거나 사용할 키가 없을 때 발생."""


def read_json(text: str) -> dict:
    """AI가 돌려준 글에서 JSON 객체를 꺼낸다. 없으면 ValueError."""
    reply = json.loads(text[text.index("{"):text.rindex("}") + 1])
    if not isinstance(reply, dict):
        raise ValueError("객체가 아님")
    return reply


def _call_groq(api_key: str, model: str, messages: list[dict], max_tokens: int, schema: dict | None) -> tuple[str, int]:
    from groq import Groq  # 키가 없는 환경에서도 앱이 뜨도록 필요할 때 불러온다

    extra = {"reasoning_effort": "low"} if "gpt-oss" in model else {}  # 추론 토큰 절약
    if schema:                                                         # 정해진 칸을 모두 채운 JSON만 나오게 강제한다
        extra["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": schema}}
    resp = Groq(api_key=api_key, max_retries=0, timeout=TIMEOUT).chat.completions.create(
        model=model, messages=messages, max_tokens=max_tokens, temperature=0.2, **extra)
    text = resp.choices[0].message.content
    if not text:
        raise RuntimeError("빈 응답")
    return text, (resp.usage.total_tokens if resp.usage else 0)


def _call_gemini(api_key: str, model: str, messages: list[dict], max_tokens: int, schema: dict | None) -> tuple[str, int]:
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                for m in messages if m["role"] != "system"]
    config = {"maxOutputTokens": max_tokens}
    if schema:                                             # Groq와 같은 모양의 JSON만 나오게 강제한다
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
    return text, int(data.get("usageMetadata", {}).get("totalTokenCount", 0))


def _reason(error: Exception) -> str:
    """종류와 상태 번호만. 오류 문구에는 키 값이 섞일 수 있다"""
    return f"{type(error).__name__} {getattr(error, 'code', None) or getattr(error, 'status_code', '')}".strip()


def _may_pass(error: Exception) -> bool:
    """다시 부르면 나아질 실패인가? 서버가 붐빈 것(5xx)과 Groq가 정해진 모양을 어긴 답"""
    code = getattr(error, "code", None) or getattr(error, "status_code", None)
    return isinstance(code, int) and code >= 500 or "json_validate_failed" in str(getattr(error, "body", ""))


def chat(messages: list[dict], max_tokens: int = MAX_OUTPUT_TOKENS, schema: dict | None = None) -> tuple[str, int, str]:
    """(답변, 사용 토큰, 사용 모델)을 반환한다. schema를 주면 그 모양의 JSON을 받는다."""
    groq, gemini = (os.getenv(name, "").strip() for name in ("GROQ_API_KEY", "GEMINI_API_KEY"))
    providers = {name: (call, key, model) for call, key, name, model in (
        (_call_gemini, gemini, "gemini", os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")),
        (_call_gemini, gemini, "gemini2", os.getenv("GEMINI_MODEL_2", "gemini-3.1-flash-lite")),
        (_call_groq, groq, "groq", os.getenv("GROQ_MODEL", "openai/gpt-oss-20b"))) if key and model}
    if not providers:
        raise LLMUnavailable("Groq 또는 Gemini API 키가 없습니다.")

    last_error = None
    for wait, name in ORDER:
        if name not in providers:
            continue
        if last_error:
            time.sleep(wait)
        fn, key, model = providers[name]
        try:
            text, tokens = fn(key, model, messages, max_tokens, schema)
            return text, tokens, f"{name}:{model}"
        except Exception as e:
            last_error = e
            logger.warning("AI 실패: %s:%s %s", name, model, _reason(e))
            if not _may_pass(e):                           # 한도 초과(429), 잘못된 키, 모델 오류, 시간 초과는 다시 부르지 않는다
                del providers[name]
    raise LLMUnavailable(_reason(last_error))
