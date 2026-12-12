import json
import os
import re
from typing import Dict, List, Literal, Optional
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

QUESTIONS_FILE_PATH = os.getenv("QUESTIONS_FILE", "questions_3925.json")
ANSWERS_FILE_PATH = os.getenv("ANSWERS_FILE", "answerkeys_3925.json")

CATEGORY_PREFIXES: Dict[str, str] = {
    "geography": "g",
    "islamic": "i",
    "general": "q",
    "science": "s",
    "computer": "C",
    "history": "H",
    "math_logic": "M",
    "literature": "L",
    "current_affair": "CA",
    "sports": "SP",
    "health": "HE",
}


class OptionsModel(BaseModel):
    a: str = Field(..., min_length=1)
    b: str = Field(..., min_length=1)
    c: str = Field(..., min_length=1)
    d: str = Field(..., min_length=1)


class GeneratedQuestion(BaseModel):
    question: str = Field(..., min_length=5)
    options: OptionsModel
    answer: Literal["a", "b", "c", "d"]


class QuestionBatch(BaseModel):
    questions: List[GeneratedQuestion]


def normalize_text(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", text.strip().lower())
    cleaned = re.sub(r"[^\w\s]", "", cleaned)
    return cleaned


def get_next_key_numbers(data: Dict[str, dict]) -> Dict[str, int]:
    max_nums: Dict[str, int] = {prefix: 0 for prefix in CATEGORY_PREFIXES.values()}

    for key in data.keys():
        match = re.match(r"^([A-Za-z]+?)(\d+)$", key)
        if match:
            prefix, num_str = match.group(1), match.group(2)
            num = int(num_str)
            if prefix not in max_nums or num > max_nums[prefix]:
                max_nums[prefix] = num

    return max_nums


def extract_json_payload(raw_text: str) -> dict:
    text = raw_text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    return json.loads(text)


def generate_questions_for_category(
    client: genai.Client,
    category_id: str,
    count: int,
    existing_questions_sample: List[str],
    model_name: str = "gemini-2.5-flash",
) -> List[GeneratedQuestion]:
    sample_preview = "\n".join(f"- {q}" for q in existing_questions_sample[-40:])

    prompt = f"""
Create {count} new, accurate, clear multiple-choice quiz questions for the category "{category_id}".
Use Google Search when needed so facts, figures, and recent events (up to December 2026) are accurate.

Rules:
1. Every question must have exactly 4 options: "a", "b", "c", "d".
2. Include "answer" as one of "a", "b", "c", or "d" indicating the single correct option.
3. Make sure the questions are distinct and DO NOT duplicate or closely paraphrase any of these existing questions:
{sample_preview}
4. Keep questions concise, factual, and unambiguous.
5. Return ONLY valid JSON matching this exact schema (no markdown explanation):
{{
  "questions": [
    {{
      "question": "Question text here?",
      "options": {{
        "a": "Option A",
        "b": "Option B",
        "c": "Option C",
        "d": "Option D"
      }},
      "answer": "a"
    }}
  ]
}}
"""

    response = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0.7,
        ),
    )

    if not response.text:
        return []

    parsed = extract_json_payload(response.text)
    batch = QuestionBatch.model_validate(parsed)
    return batch.questions


def add_new_questions(
    questions_path: str = QUESTIONS_FILE_PATH,
    answers_path: str = ANSWERS_FILE_PATH,
    questions_per_category: int = 3,
    categories: Optional[List[str]] = None,
) -> int:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is missing.")

    if not os.path.exists(questions_path):
        raise FileNotFoundError(f"Questions JSON file not found: {questions_path}")

    with open(questions_path, "r", encoding="utf-8") as f:
        questions_data: Dict[str, dict] = json.load(f)

    if os.path.exists(answers_path):
        with open(answers_path, "r", encoding="utf-8") as f:
            answers_data: Dict[str, str] = json.load(f)
    else:
        answers_data = {}

    existing_normalized = {
        normalize_text(item.get("question", ""))
        for item in questions_data.values()
        if isinstance(item, dict) and item.get("question")
    }

    existing_by_cat: Dict[str, List[str]] = {}
    for item in questions_data.values():
        if isinstance(item, dict):
            cat = item.get("categoryId", "general")
            q_text = item.get("question", "")
            if q_text:
                existing_by_cat.setdefault(cat, []).append(q_text)

    next_nums = get_next_key_numbers(questions_data)
    target_categories = categories or list(CATEGORY_PREFIXES.keys())

    client = genai.Client(api_key=api_key)
    added_count = 0

    for cat in target_categories:
        prefix = CATEGORY_PREFIXES.get(cat, "q")
        cat_existing = existing_by_cat.get(cat, [])

        try:
            generated = generate_questions_for_category(
                client=client,
                category_id=cat,
                count=questions_per_category,
                existing_questions_sample=cat_existing,
            )
        except Exception as exc:
            print(f"[WARN] Failed generating for category '{cat}': {exc}")
            continue

        for q_obj in generated:
            norm_q = normalize_text(q_obj.question)
            if not norm_q or norm_q in existing_normalized:
                print(f"[SKIP DUPLICATE] {q_obj.question}")
                continue

            next_nums[prefix] = next_nums.get(prefix, 0) + 1
            new_key = f"{prefix}{next_nums[prefix]}"

            questions_data[new_key] = {
                "categoryId": cat,
                "isActive": True,
                "options": {
                    "a": q_obj.options.a.strip(),
                    "b": q_obj.options.b.strip(),
                    "c": q_obj.options.c.strip(),
                    "d": q_obj.options.d.strip(),
                },
                "question": q_obj.question.strip(),
            }
            answers_data[new_key] = q_obj.answer

            existing_normalized.add(norm_q)
            existing_by_cat.setdefault(cat, []).append(q_obj.question.strip())
            added_count += 1
            print(f"[ADDED {new_key}] ({cat}) ans={q_obj.answer} | {q_obj.question.strip()}")

    with open(questions_path, "w", encoding="utf-8") as f:
        json.dump(questions_data, f, indent=2, ensure_ascii=False)
        f.write("\n")

    with open(answers_path, "w", encoding="utf-8") as f:
        json.dump(answers_data, f, indent=2, ensure_ascii=False)
        f.write("\n")

    print(f"\nTotal new questions added: {added_count}")
    return added_count


if __name__ == "__main__":
    per_cat = int(os.getenv("QUESTIONS_PER_CATEGORY", "3"))
    cats_env = os.getenv("TARGET_CATEGORIES", "").strip()
    selected_cats = [c.strip() for c in cats_env.split(",") if c.strip()] if cats_env else None
    add_new_questions(
        questions_path=QUESTIONS_FILE_PATH,
        answers_path=ANSWERS_FILE_PATH,
        questions_per_category=per_cat,
        categories=selected_cats,
    )
