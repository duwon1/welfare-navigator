"""뜻을 읽는 일은 AI만, 고정된 일은 코드만 맡는지 지킨다.

여기서 실패하면 낱말을 더하지 말고, AI의 지시문이나 읽는 칸을 고친다. (docs/decisions.md 1번)
"""
import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = {p.name: ast.parse(p.read_text(encoding="utf-8")) for p in ROOT.glob("*.py")}
AI_FILES = {"understand.py", "picker.py", "confirm.py", "answer.py", "reader.py"}
KOREAN = re.compile("[가-힣]")
# 뜻이 아니라 숫자의 모양을 읽는 것 하나만 남긴다: '20만', '1억'
ALLOWED = {("facts.py", r"(\d[\d,]*(?:\.\d+)?)(천만|백만|십만|억|만|천)?")}


def _calls(tree):
    return (n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute))


def _texts(node):
    return [c.value for c in ast.walk(node) if isinstance(c, ast.Constant) and isinstance(c.value, str)]


class RoleTests(unittest.TestCase):
    def test_no_rule_reads_korean_words(self):
        """글자 규칙에 한글 낱말이 들어가면 처음 보는 말마다 하나씩 더해야 한다"""
        found = {(name, text) for name, tree in FILES.items() for call in _calls(tree) if isinstance(call.func.value, ast.Name) and call.func.value.id == "re"
                 for arg in call.args[:1] for text in _texts(arg) if KOREAN.search(text.replace("가-힣", ""))}
        self.assertEqual(found, ALLOWED)

    def test_no_text_is_searched_for_korean_words(self):
        """'대출' in 글, 글.startswith("생계급여") 같은 것도 낱말 규칙이다"""
        found = [(name, ast.unparse(n)) for name, tree in FILES.items() for n in ast.walk(tree)
                 if (isinstance(n, ast.Compare) and any(isinstance(op, (ast.In, ast.NotIn)) for op in n.ops) and isinstance(n.left, ast.Constant) and isinstance(n.left.value, str) and KOREAN.search(n.left.value))
                 or (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in ("startswith", "endswith", "find", "index", "count", "replace", "removesuffix", "removeprefix")
                     and any(KOREAN.search(text) for arg in n.args for text in _texts(arg)))]
        self.assertEqual(found, [])

    def test_only_five_files_talk_to_the_ai(self):
        prompts = {name for name, tree in FILES.items() if any(isinstance(t, ast.Name) and "PROMPT" in t.id for n in ast.walk(tree) if isinstance(n, ast.Assign) for t in n.targets)}
        self.assertEqual(prompts, AI_FILES)

    def test_no_word_list_files(self):
        self.assertEqual([p.name for p in ROOT.glob("*.txt")], ["requirements.txt"])


if __name__ == "__main__":
    unittest.main()
