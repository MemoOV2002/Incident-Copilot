"""Ask the agent every exam question and check its answers."""

import json
import pathlib
import re
import sys

import anthropic

from agent import ask

QUESTIONS = json.loads((pathlib.Path(__file__).parent / "exam.json").read_text())


def contains(answer: str, value: str) -> bool:
    return re.search(rf"(?<![\d.]){re.escape(value)}(?!\d)", answer, re.IGNORECASE) is not None


def passed(answer: str, expect: list[list[str]]) -> bool:
    answer = answer.replace(",", "")
    return all(any(contains(answer, value) for value in options) for options in expect)


def main() -> None:
    wanted = {int(arg) for arg in sys.argv[1:]}
    questions = [q for q in QUESTIONS if not wanted or q["id"] in wanted]
    score = 0
    for q in questions:
        print(f"\n=== Q{q['id']}: {q['question']}")
        try:
            answer = ask(q["question"])
        except anthropic.APIError as error:
            answer = f"Model error: {error}"
        ok = passed(answer, q["expect"])
        score += ok
        print(answer)
        print("PASS" if ok else f"FAIL, expected {q['expect']}")
    print(f"\nScore: {score}/{len(questions)}")


if __name__ == "__main__":
    main()
