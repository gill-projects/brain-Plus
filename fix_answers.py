import json
import os
import time
from google import genai
from google.genai import types

QUESTIONS_FILE = "questions_3925.json"
ANSWERS_FILE = "answerKeys_3925.json"
MODEL_NAME = "gemini-4-hydrogen"


def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def audit_question(client, question_item, current_answer):
    prompt = (
        "Verify the correct answer for this multiple-choice or quiz question. "
        "Reply with ONLY the exact verified answer value matching the option/key format "
        "(for example A, B, C, D or the exact option text).\n\n"
        f"Question data: {json.dumps(question_item, ensure_ascii=False)}\n"
        f"Current answer key: {json.dumps(current_answer, ensure_ascii=False)}"
    )
    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[{"google_search": {}}],
            temperature=0,
        ),
    )
    return (response.text or "").strip()


def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set.")

    client = genai.Client(api_key=api_key)
    questions_data = load_json(QUESTIONS_FILE)
    answers_data = load_json(ANSWERS_FILE)

    changed = False

    if isinstance(questions_data, list) and isinstance(answers_data, dict):
        for idx, q in enumerate(questions_data):
            qid = str(q.get("id", idx))
            key = qid if qid in answers_data else (str(idx) if str(idx) in answers_data else None)
            if key is None:
                continue
            current_val = answers_data[key]
            verified_val = audit_question(client, q, current_val)
            if verified_val and str(verified_val) != str(current_val):
                answers_data[key] = verified_val
                changed = True
            time.sleep(0.5)

    elif isinstance(questions_data, list) and isinstance(answers_data, list):
        by_id = {str(item.get("id")): item for item in answers_data if isinstance(item, dict) and "id" in item}
        for idx, q in enumerate(questions_data):
            qid = str(q.get("id", idx))
            target = by_id.get(qid)
            if target is not None and "answer" in target:
                current_val = target["answer"]
                verified_val = audit_question(client, q, current_val)
                if verified_val and str(verified_val) != str(current_val):
                    target["answer"] = verified_val
                    changed = True
            elif idx < len(answers_data):
                current_val = answers_data[idx]
                verified_val = audit_question(client, q, current_val)
                if verified_val and str(verified_val) != str(current_val):
                    answers_data[idx] = verified_val
                    changed = True
            time.sleep(0.5)

    if changed:
        save_json(ANSWERS_FILE, answers_data)
        print("Updated answerKeys_3925.json")
    else:
        print("No answer key corrections needed.")


if __name__ == "__main__":
    main()
