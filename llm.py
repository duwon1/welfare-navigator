"""LLM 호출 (Groq, Google Gemini).

- 키는 환경 변수(PC에서는 .env)에서 읽는다.
- Groq → Gemini 순서로 시도하고, 모델이 실패(한도 초과 등)하면 대체 모델로 넘어간다.
- 쓸 수 있는 키가 하나도 없거나 모두 실패하면 LLMUnavailable → 챗봇은 나중에 다시 시도해 달라고 안내한다.
"""
import json
import os
import urllib.error
import urllib.request

MAX_OUTPUT_TOKENS = 400
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


class LLMUnavailable(Exception):
    """모든 호출이 실패했거나 사용할 키가 없을 때 발생."""


def _groq_models() -> list[str]:
    primary = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    fallback = os.getenv("GROQ_FALLBACK_MODEL", "openai/gpt-oss-120b")
    return list(dict.fromkeys([primary, fallback]))


def _gemini_models() -> list[str]:
    primary = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    fallback = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-2.5-flash-lite")
    return list(dict.fromkeys([primary, fallback]))


def _call_groq(api_key: str, model: str, messages: list[dict], max_tokens: int, schema: dict | None) -> tuple[str, int]:
    from groq import Groq  # 키가 없는 환경에서도 앱이 뜨도록 필요할 때 불러온다

    extra = {"reasoning_effort": "low"} if "gpt-oss" in model else {}  # 추론 토큰 절약
    if schema:                                                         # 정해진 칸을 모두 채운 JSON만 나오게 강제한다
        extra["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": schema}}
    resp = Groq(api_key=api_key).chat.completions.create(
        model=model, messages=messages, max_tokens=max_tokens, temperature=0.2, **extra)
    text = resp.choices[0].message.content
    if not text:
        raise RuntimeError("빈 응답")
    return text, (resp.usage.total_tokens if resp.usage else 0)


def _call_gemini(api_key: str, model: str, messages: list[dict], max_tokens: int, schema: dict | None) -> tuple[str, int]:
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                for m in messages if m["role"] != "system"]
    config = {"maxOutputTokens": max_tokens, "temperature": 0.2}
    if "flash" in model:
        config["thinkingConfig"] = {"thinkingBudget": 0}   # 생각 토큰 절약
    if schema:
        config["responseMimeType"] = "application/json"
    body = {"contents": contents, "generationConfig": config}
    if system:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    req = urllib.request.Request(
        GEMINI_URL.format(model=model), data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.load(resp)
    parts = data["candidates"][0]["content"]["parts"]
    text = "".join(p.get("text", "") for p in parts)
    if not text:
        raise RuntimeError("빈 응답")
    return text, int(data.get("usageMetadata", {}).get("totalTokenCount", 0))


def chat(messages: list[dict], max_tokens: int = MAX_OUTPUT_TOKENS, schema: dict | None = None) -> tuple[str, int, str]:
    """(답변, 사용 토큰, 사용 모델)을 반환한다. schema를 주면 그 모양의 JSON을 받고, 더 정확한 큰 모델을 먼저 쓴다."""
    groq, gemini = (os.getenv(name, "").strip() for name in ("GROQ_API_KEY", "GEMINI_API_KEY"))
    attempts = [(_call_groq, groq, m, f"groq:{m}") for m in _groq_models()[::-1 if schema else 1] if groq]
    attempts += [(_call_gemini, gemini, m, f"gemini:{m}") for m in _gemini_models() if gemini]
    if not attempts:
        raise LLMUnavailable("Groq 또는 Gemini API 키가 없습니다.")

    last_error = None
    for fn, key, model, label in attempts:
        try:
            text, tokens = fn(key, model, messages, max_tokens, schema)
            return text, tokens, label
        except Exception as e:  # 한도 초과(429), 잘못된 키, 모델 오류 모두 다음 후보로
            last_error = e
    # 키 값이 오류 문구에 섞이지 않도록 종류만 전달한다
    raise LLMUnavailable(type(last_error).__name__)
