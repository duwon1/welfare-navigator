"""Gemini를 부르다 실패했을 때의 테스트. 인터넷을 쓰지 않는다."""
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import chatbot  # noqa: E402
import limits  # noqa: E402
import llm  # noqa: E402


def reply(text, reason="STOP"):
    return io.BytesIO(json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": reason}], "usageMetadata": {"totalTokenCount": 7}}).encode())


class CallTests(unittest.TestCase):
    def call(self, *answers, **kwargs):
        """두 모델이 차례로 answers를 낸다. 부른 모델의 이름을 self.used에 남긴다."""
        self.used, answers = [], list(answers)

        def urlopen(req, timeout):
            self.used.append(req.full_url.split("/")[-1].split(":")[0])
            one = answers.pop(0)
            if isinstance(one, Exception):
                raise one
            return one
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "test", "GEMINI_MODEL": "first", "GEMINI_MODEL_2": "second"}), mock.patch.object(llm.urllib.request, "urlopen", urlopen), \
                mock.patch.object(llm.time, "sleep"), self.assertLogs(llm.logger, "WARNING") as logs:
            llm.logger.warning("시작")
            self.logs = logs
            return llm.chat([{"role": "user", "content": "안녕"}], **kwargs)

    def test_cut_answer_goes_to_the_next_model(self):
        self.assertEqual(self.call(reply("필요한 서류는 신분증, 그리고 임", "MAX_TOKENS"), reply("신분증이 필요해요."))[0::2], ("신분증이 필요해요.", "second"))

    def test_model_that_hung_is_not_waited_for_again(self):
        """한 메시지에 AI를 세 번 부른다. 멈춘 모델을 매번 20초씩 기다리지 않는다"""
        slow = set()
        self.call(TimeoutError(), reply("하나"), slow=slow)
        self.assertEqual((self.used, slow), (["first", "second"], {"first"}))
        self.call(reply("둘"), slow=slow)
        self.assertEqual(self.used, ["second"])
        self.call(reply("셋"), slow={"first", "second"})      # 둘 다 멈췄던 것이면 그래도 불러 본다
        self.assertEqual(self.used, ["first"])

    def test_busy_model_is_not_remembered_as_hung(self):
        slow = set()
        self.call(llm.urllib.error.HTTPError("u", 429, "", {}, None), reply("하나"), slow=slow)
        self.assertEqual(slow, set())


class DailyCountTests(unittest.TestCase):
    def setUp(self):
        limits.reset()
        self.addCleanup(limits.reset)

    def test_failed_message_does_not_use_up_the_day(self):
        with mock.patch.dict("os.environ", {"AI_DAILY_LIMIT": "1"}), mock.patch.object(chatbot.llm, "chat", side_effect=[llm.LLMUnavailable("붐빔"), ("답", 1, "m"), ("답", 1, "m")]):
            with self.assertRaises(llm.LLMUnavailable):
                chatbot._ai_caller()([])
            self.assertEqual(chatbot._ai_caller()([])[0], "답")
            with self.assertRaises(chatbot.DailyLimitReached):
                chatbot._ai_caller()([])

    def test_failure_after_an_answer_still_counts(self):
        with mock.patch.dict("os.environ", {"AI_DAILY_LIMIT": "1"}), mock.patch.object(chatbot.llm, "chat", side_effect=[("답", 1, "m"), llm.LLMUnavailable("붐빔")]):
            chat = chatbot._ai_caller()
            chat([])
            with self.assertRaises(llm.LLMUnavailable):
                chat([])
            with self.assertRaises(chatbot.DailyLimitReached):
                chatbot._ai_caller()([])


if __name__ == "__main__":
    unittest.main()
