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


# 한글이 든 목록과 표. 공공데이터의 칸 값, 화면에 적는 말, 버튼, AI에게 고르게 하는 값뿐이다. 글에서 찾을 낱말을 여기에 더하지 않는다
TABLES = {"regions.py": {"SIDO_ALIASES", "LOCAL_TYPES", "SIDO_TYPES", "NATIONAL_TYPES"}, "conditions.py": {"TARGETS", "STATUS", "FIELD_LABELS"}, "questions.py": {"OPTIONS", "FAMILY"},
          "chatbot.py": {"QUESTION_TEXT"}, "cards.py": {"KINDS", "HOW", "DEADLINE"}, "facts.py": {"PER", "BASIC_LIMITS", "UNITS"},
          "understand.py": {"ASKED", "FACTS"}, "picker.py": {"INCOME", "DIRECT, SIMILAR"}, "reader.py": {"SOURCES", "RECORD"}, "confirm.py": {"GIVES", "HAS"}}


def _texts(node):
    return [c.value for c in ast.walk(node) if isinstance(c, ast.Constant) and isinstance(c.value, str)]


def _table_parts(tree):
    return [n for top in tree.body if isinstance(top, ast.Assign) for n in ast.walk(top)]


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

    def test_word_lists_are_only_the_fixed_tables(self):
        kinds = (ast.Tuple, ast.List, ast.Set, ast.Dict, ast.DictComp, ast.ListComp, ast.Call)
        for name, tree in FILES.items():
            top = {ast.unparse(n.targets[0]).strip("()") for n in tree.body if isinstance(n, ast.Assign) and isinstance(n.value, kinds) and any(KOREAN.search(t) for t in _texts(n.value))
                   and not ast.unparse(n.value).startswith("re.compile")}
            with self.subTest(file=name):
                self.assertEqual(top - {"SCHEMA", "_PICK", "_CHECK"}, TABLES.get(name, set()))

    def test_no_function_looks_for_words_in_a_text(self):
        """any(w in 글 for w in ("대출", "융자"))처럼 함수 안에 적은 낱말 묶음"""
        found = [(name, ast.unparse(n)[:80]) for name, tree in FILES.items() for n in ast.walk(tree) if isinstance(n, (ast.GeneratorExp, ast.ListComp, ast.SetComp, ast.Compare))
                 for part in ([g.iter for g in n.generators] if not isinstance(n, ast.Compare) else [c for op, c in zip(n.ops, n.comparators) if isinstance(op, (ast.In, ast.NotIn))])
                 if isinstance(part, (ast.Tuple, ast.List, ast.Set)) and sum(bool(KOREAN.search(t)) for t in _texts(part)) and n not in _table_parts(tree)]
        self.assertEqual(found, [])

    def test_only_five_files_talk_to_the_ai(self):
        prompts = {name for name, tree in FILES.items() if any("너는" in t for t in _texts(tree))}
        self.assertEqual(prompts, AI_FILES)

    def test_no_word_list_files(self):
        self.assertEqual([p.name for p in ROOT.glob("*.txt")], ["requirements.txt"])


if __name__ == "__main__":
    unittest.main()
