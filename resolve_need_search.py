import json
import os
import time
from google import genai
from google.genai import types

QUESTIONS_FILE = "questions_3925.json"
ANSWERS_FILE = "answerKeys_3925.json"
PROGRESS_FILE = "audit_progress.json"
MODEL_NAME = os.environ.get("MODEL_NAME", "gemini-4-hydrogen")

MAX_QUESTIONS_PER_RUN = int(os.environ.get("MAX_QUESTIONS_PER_RUN", "2"))
SLEEP_SECONDS = float(os.environ.get("SLEEP_SECONDS", "3.0"))
NEED_SEARCH_TAG = "NEED_SEARCH"


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def build_question_map(questions_data):
    qmap = {}
    if isinstance(questions_data, dict):
        for k, v in questions_data.items():
            if isinstance(v, dict):
                qid = str(v.get("id", k))
                qmap[qid] = v
    elif isinstance(questions_data, list):
        for idx, q in enumerate(questions_data):
            if isinstance(q, dict):
                qid = str(q.get("id", idx))
                qmap[qid] = q
    return qmap


def get_current_answer(answers_data, qid):
    if isinstance(answers_data, dict):
        return answers_data.get(qid)
    if isinstance(answers_data, list):
        for item in answers_data:
            if isinstance(item, dict) and str(item.get("id")) == qid:
                return item.get("answer")
    return None


def set_answer(answers_data, qid, new_val):
    if isinstance(answers_data, dict):
        if qid in answers_data:
            answers_data[qid] = new_val
            return True
    elif isinstance(answers_data, list):
        for item in answers_data:
            if isinstance(item, dict) and str(item.get("id")) == qid:
                item["answer"] = new_val
                return True
    return False


def parse_json_map(raw_text):
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        lines = [line for line in lines if not line.strip().startswith("```")]
        cleaned = "\n".join(lines).strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else {}
    except json.JSONDecodeError:
        return {}


def resolve_batch_with_search(client, entries):
    payload = [
        {
            "id": item["id"],
            "question": item["question"],
            "current_answer": item["current_answer"],
        }
        for item in entries
    ]

    prompt = (
        "Verify and return the exact correct answer for each quiz question below. "
        "Use Google Search if needed to confirm facts or recent details. "
        "Return ONLY a valid JSON object mapping each question 'id' to its exact "
        "verified answer value matching the existing answer format "
        '(for example "a", "b", "c", "d" or exact option text). '
        f'If still uncertain, return "{NEED_SEARCH_TAG}". '
        "Do not include markdown fences or extra explanation.\n\n"
        f"{json.dumps(payload, ensure_ascii=False)}"
    )

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
            temperature=0,
        ),
    )
    return parse_json_map(response.text)


def main():
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY environment variable is not set.")

    client = genai.Client(api_key=api_key)

    questions_data = load_json(QUESTIONS_FILE, default=[])
    answers_data = load_json(ANSWERS_FILE, default={})
    progress = load_json(
        PROGRESS_FILE,
        default={
            "checked_ids": [],
            "need_search_ids": [],
            "updated_keys": {},
            "last_updated": None,
        },
    )

    need_search_list = [str(x) for x in progress.get("need_search_ids", [])]
    if not need_search_list:
        print("No questions pending in need_search_ids.")
        return

    qmap = build_question_map(questions_data)
    target_ids = need_search_list[:MAX_QUESTIONS_PER_RUN]

    entries = []
    for qid in target_ids:
        if qid in qmap:
            entries.append(
                {
                    "id": qid,
                    "question": qmap[qid],
                    "current_answer": get_current_answer(answers_data, qid),
                }
            )

    if not entries:
        print("None of the target need_search_ids were found in questions file.")
        return

    resolved_map = resolve_batch_with_search(client, entries)
    remaining_need_search = set(need_search_list)
    updated_keys = progress.get("updated_keys", {})
    answers_changed = False
    resolved_count = 0

    for entry in entries:
        qid = entry["id"]
        old_val = entry["current_answer"]
        new_val = resolved_map.get(qid)

        if new_val is None or str(new_val).strip() == "":
            continue

        new_clean = str(new_val).strip()
        if new_clean.upper() == NEED_SEARCH_TAG:
            continue

        if set_answer(answers_data, qid, new_clean):
            if str(old_val) != new_clean:
                updated_keys[qid] = {"old": old_val, "new": new_clean}
            answers_changed = True
            resolved_count += 1
            remaining_need_search.discard(qid)

        if SLEEP_SECONDS > 0:
            time.sleep(SLEEP_SECONDS)

    progress["need_search_ids"] = list(remaining_need_search)
    progress["updated_keys"] = updated_keys
    progress["last_updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    if answers_changed:
        save_json(ANSWERS_FILE, answers_data)

    save_json(PROGRESS_FILE, progress)
    print(
        f"Resolved {resolved_count}/{len(entries)} search questions. "
        f"Remaining in need_search_ids: {len(remaining_need_search)}"
    )


if __name__ == "__main__":
    main()
