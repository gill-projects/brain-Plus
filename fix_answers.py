import json
import os
import time
from google import genai
from google.genai import types

QUESTIONS_FILE = "questions_3925.json"
ANSWERS_FILE = "answerKeys_3925.json"
PROGRESS_FILE = "audit_progress.json"
MODEL_NAME = "gemini-4-hydrogen"

BATCH_SIZE = int(os.environ.get("BATCH_SIZE", "5"))
BATCHES_PER_RUN = int(os.environ.get("BATCHES_PER_RUN", "1"))
SLEEP_SECONDS = float(os.environ.get("SLEEP_SECONDS", "2.0"))
NEED_SEARCH_TAG = "NEED_SEARCH"


def load_json(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def normalize_questions(questions_data):
    items = []
    if isinstance(questions_data, dict):
        for k, v in questions_data.items():
            if isinstance(v, dict):
                qid = str(v.get("id", k))
                items.append((qid, v))
    elif isinstance(questions_data, list):
        for idx, q in enumerate(questions_data):
            if isinstance(q, dict):
                qid = str(q.get("id", idx))
                items.append((qid, q))
    return items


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


def audit_batch_without_search(client, batch_entries):
    payload = [
        {
            "id": item["id"],
            "question": item["question"],
            "current_answer": item["current_answer"],
        }
        for item in batch_entries
    ]

    prompt = (
        "Verify the correct answer for each quiz question in the batch below using your own knowledge only. "
        "Do NOT use external search. "
        "If a question requires recent/live facts or you are not confident without search, "
        f'set its value to "{NEED_SEARCH_TAG}". '
        "Otherwise return the exact verified answer value matching the existing answer format "
        '(for example "a", "b", "c", "d" or exact option text). '
        "Return ONLY a valid JSON object mapping each question 'id' to its value, "
        "with no markdown fences or extra explanation.\n\n"
        f"{json.dumps(payload, ensure_ascii=False)}"
    )

    response = client.models.generate_content(
        model=MODEL_NAME,
        contents=prompt,
        config=types.GenerateContentConfig(temperature=0),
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

    checked_set = set(str(x) for x in progress.get("checked_ids", []))
    need_search_set = set(str(x) for x in progress.get("need_search_ids", []))
    updated_keys = progress.get("updated_keys", {})

    all_questions = normalize_questions(questions_data)
    remaining = [(qid, q) for (qid, q) in all_questions if qid not in checked_set]

    if not remaining:
        print("All questions have already been audited.")
        return

    answers_changed = False
    processed_count = 0

    for b_idx in range(BATCHES_PER_RUN):
        start = b_idx * BATCH_SIZE
        end = start + BATCH_SIZE
        chunk = remaining[start:end]
        if not chunk:
            break

        batch_entries = [
            {
                "id": qid,
                "question": q_obj,
                "current_answer": get_current_answer(answers_data, qid),
            }
            for qid, q_obj in chunk
        ]

        verified_map = audit_batch_without_search(client, batch_entries)

        for entry in batch_entries:
            qid = entry["id"]
            old_val = entry["current_answer"]
            new_val = verified_map.get(qid)

            checked_set.add(qid)
            processed_count += 1

            if new_val is None or str(new_val).strip() == "":
                continue

            new_clean = str(new_val).strip()

            if new_clean.upper() == NEED_SEARCH_TAG:
                need_search_set.add(qid)
                if str(old_val) != NEED_SEARCH_TAG and set_answer(answers_data, qid, NEED_SEARCH_TAG):
                    answers_changed = True
                continue

            need_search_set.discard(qid)
            if str(old_val) != new_clean and set_answer(answers_data, qid, new_clean):
                updated_keys[qid] = {"old": old_val, "new": new_clean}
                answers_changed = True

        if b_idx < BATCHES_PER_RUN - 1 and SLEEP_SECONDS > 0:
            time.sleep(SLEEP_SECONDS)

    progress["checked_ids"] = list(checked_set)
    progress["need_search_ids"] = list(need_search_set)
    progress["updated_keys"] = updated_keys
    progress["last_updated"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    if answers_changed:
        save_json(ANSWERS_FILE, answers_data)
        print(f"Updated {ANSWERS_FILE} across {processed_count} audited questions.")
    else:
        print(f"Audited {processed_count} questions; no answer key corrections needed.")

    save_json(PROGRESS_FILE, progress)
    print(
        f"Saved progress to {PROGRESS_FILE}. "
        f"Total checked: {len(checked_set)}, Need search: {len(need_search_set)}"
    )


if __name__ == "__main__":
    main()
