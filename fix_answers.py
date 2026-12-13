import json
import os
import re
from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field
from google import genai
from google.genai import types

QUESTIONS_PATH = os.getenv("QUESTIONS_FILE", "questions_3925.json")
ANSWERS_PATH = os.getenv("ANSWERS_FILE", "answerKeys_3925.json")
TARGET_KEYS_ENV = os.getenv("TARGET_KEYS", "").strip()
MAX_CHECK = int(os.getenv("MAX_CHECK", "30"))


class AnswerAuditResult(BaseModel):
    correct_answer: Literal["a", "b", "c", "d"]
    is_current_correct: bool
    reason: str = Field(..., max_length=200)


def extract_json(text: str) -> dict:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return json.loads(cleaned)


def resolve_keys(questions_data: dict, raw_targets: str) -> List[str]:
    if not raw_targets:
        return list(questions_data.keys())[:MAX_CHECK]

    resolved: List[str] = []
    for token in [t.strip() for t in raw_targets.split(",") if t.strip()]:
        if token in questions_data:
            resolved.append(token)
        elif token.isdigit():
            # اگر صارف نے صرف نمبر دیا ہو (مثلاً 36) تو ملتی جلتی key تلاش کریں
            matches = [k for k in questions_data.keys() if re.search(rf"{token}$", k)]
            resolved.extend(matches)
    return resolved[:MAX_CHECK] if resolved else list(questions_data.keys())[:MAX_CHECK]


def audit_single_question(
    client: genai.Client,
    q_key: str,
    q_item: dict,
    current_ans: Optional[str],
    model_name: str = "gemini-2.5-flash",
) -> Optional[AnswerAuditResult]:
    opts = q_item.get("options", {})
    prompt = f"""
Verify the single factually correct multiple-choice option ("a", "b", "c", or "d") for this question.
Use Google Search if needed to verify facts.

Question ID: {q_key}
Question: {q_item.get("question", "")}
Options:
- a: {opts.get("a", "")}
- b: {opts.get("b", "")}
- c: {opts.get("c", "")}
- d: {opts.get("d", "")}

Current recorded answer key: {current_ans or "missing"}

Return ONLY valid JSON:
{{
  "correct_answer": "a",
  "is_current_correct": true,
  "reason": "Brief factual reason"
}}
"""
    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.1,
        ),
    )
    if not response.text:
        return None
    parsed = extract_json(response.text)
    return AnswerAuditResult.model_validate(parsed)


def main() -> None:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is missing.")

    q_path = Path(QUESTIONS_PATH) if "Path" in globals() else __import__("pathlib").Path(QUESTIONS_PATH)
    a_path = Path(ANSWERS_PATH) if "Path" in globals() else __import__("pathlib").Path(ANSWERS_PATH)

    q_raw = q_path.read_text(encoding="utf-8")
    a_raw = a_path.read_text(encoding="utf-8")

    questions_data: Dict[str, dict] = json.loads(q_raw)
    answers_data: Dict[str, str] = json.loads(a_raw)

    keys_to_check = resolve_keys(questions_data, TARGET_KEYS_ENV)
    client = genai.Client(api_key=api_key)

    fixed_count = 0
    for q_key in keys_to_check:
        q_item = questions_data.get(q_key)
        if not isinstance(q_item, dict):
            continue
        curr_ans = answers_data.get(q_key)
        try:
            result = audit_single_question(client, q_key, q_item, curr_ans)
        except Exception as exc:
            print(f"[WARN] Failed auditing {q_key}: {exc}")
            continue

        if not result:
            continue

        if curr_ans != result.correct_answer or not result.is_current_correct:
            answers_data[q_key] = result.correct_answer
            fixed_count += 1
            print(f"[FIXED {q_key}] {curr_ans} -> {result.correct_answer} ({result.reason})")
        else:
            print(f"[OK {q_key}] answer={result.correct_answer}")

    if fixed_count == 0:
        print("[INFO] No wrong answers found in checked batch. Skipping file write.")
        return

    new_a_text = json.dumps(answers_data, ensure_ascii=False, indent=2) + "\n"
    a_path.write_text(new_a_text, encoding="utf-8")
    print(f"\nTotal answer keys fixed: {fixed_count}")


if __name__ == "__main__":
    main()
