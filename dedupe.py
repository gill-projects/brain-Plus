import json
import re
from pathlib import Path

QUESTIONS_PATH = Path("questions_3925.json")
ANSWERS_PATH = Path("answerKeys_3925.json")


def normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def normalize_compare_key(text: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "").strip().lower())
    return re.sub(r"[^\w\s]", "", cleaned)


def clean_options(options: dict) -> dict:
    cleaned_opts = {}
    for k, v in options.items():
        cleaned_opts[k] = normalize_text(v) if isinstance(v, str) else v
    return cleaned_opts


def clean_questions_and_answers(q_path: Path = QUESTIONS_PATH, a_path: Path = ANSWERS_PATH) -> bool:
    if not q_path.exists():
        print(f"Skipping: {q_path} not found.")
        return False

    q_raw = q_path.read_text(encoding="utf-8")
    q_data = json.loads(q_raw)
    if not isinstance(q_data, dict):
        print(f"Skipping: {q_path} is not a JSON object.")
        return False

    a_data = {}
    a_raw = ""
    if a_path.exists():
        a_raw = a_path.read_text(encoding="utf-8")
        parsed_a = json.loads(a_raw)
        if isinstance(parsed_a, dict):
            a_data = parsed_a

    seen_questions = set()
    new_q_data = {}
    new_a_data = {}
    changed = False

    for q_key, item in q_data.items():
        if not isinstance(item, dict):
            new_q_data[q_key] = item
            continue

        q_text = normalize_text(item.get("question", ""))
        comp_key = normalize_compare_key(q_text)

        if comp_key and comp_key in seen_questions:
            changed = True
            continue

        if comp_key:
            seen_questions.add(comp_key)

        cleaned_item = dict(item)
        if "question" in cleaned_item and isinstance(cleaned_item["question"], str):
            if cleaned_item["question"] != q_text:
                changed = True
            cleaned_item["question"] = q_text

        if isinstance(cleaned_item.get("options"), dict):
            cleaned_opts = clean_options(cleaned_item["options"])
            if cleaned_opts != cleaned_item["options"]:
                changed = True
            cleaned_item["options"] = cleaned_opts

        new_q_data[q_key] = cleaned_item
        if q_key in a_data:
            new_a_data[q_key] = a_data[q_key]

    if len(new_a_data) != len(a_data):
        changed = True

    new_q_text = json.dumps(new_q_data, ensure_ascii=False, indent=2) + "\n"
    if changed or new_q_text != q_raw:
        q_path.write_text(new_q_text, encoding="utf-8")
        print(f"Updated {q_path}: {len(q_data)} -> {len(new_q_data)} questions")

    if a_path.exists():
        new_a_text = json.dumps(new_a_data, ensure_ascii=False, indent=2) + "\n"
        if changed or new_a_text != a_raw:
            a_path.write_text(new_a_text, encoding="utf-8")
            print(f"Updated {a_path}: {len(a_data)} -> {len(new_a_data)} answers")

    return changed or (new_q_text != q_raw)


def main() -> None:
    updated = clean_questions_and_answers(QUESTIONS_PATH, ANSWERS_PATH)
    print(f"Done. Updated: {updated}")


if __name__ == "__main__":
    main()
