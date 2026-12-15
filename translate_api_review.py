from datetime import datetime, timezone, timedelta
import json
import os
import re
import time
import urllib.error
import urllib.request

QUESTIONS_FILE = "questions_3925.json"
ANSWERS_FILE = "answerKeys_3925.json"
REVIEW_FILE = "needs_api_review.json"

MAX_API_ITEMS = int(os.environ.get("MAX_API_ITEMS", "10"))
REQUEST_DELAY = float(os.environ.get("REQUEST_DELAY", "1.0"))
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
RAW_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_MODEL = RAW_MODEL.removeprefix("models/").strip() or "gemini-3.5-flash-lite"


def now_pkt_iso() -> str:
    pkt = timezone(timedelta(hours=5))
    return datetime.now(pkt).isoformat()


def load_json(path: str, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            print(f"Error reading {path}: {exc}")
    return default


def save_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def extract_json_object(raw_text: str):
    if not raw_text:
        return None
    cleaned = raw_text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except Exception:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except Exception:
                return None
    return None


def call_gemini_for_question(question_text: str, options_dict: dict):
    if not GEMINI_API_KEY:
        print("ERROR: GEMINI_API_KEY environment variable is missing or empty.")
        return None

    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent?key={GEMINI_API_KEY}"
    )

    prompt = (
        "Translate the following multiple-choice question and its options into clear, natural Urdu.\n"
        "Keep formulas, numbers, units, or scientific symbols intact where appropriate.\n"
        "Return ONLY valid JSON in this exact format without extra text:\n"
        '{"question_ur": "...", "options_ur": {"...": "..."}}\n\n'
        f"Question: {question_text}\n"
        f"Options JSON: {json.dumps(options_dict, ensure_ascii=False)}"
    )

    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.2},
    }

    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="ignore")
        print(f"HTTP error from Gemini API ({exc.code}) using model '{GEMINI_MODEL}': {err_body[:400]}")
        return None
    except Exception as exc:
        print(f"Network/API error calling Gemini: {exc}")
        return None

    try:
        candidates = body.get("candidates", [])
        parts = candidates[0]["content"]["parts"]
        text_out = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
        parsed = extract_json_object(text_out)
        if not isinstance(parsed, dict):
            print(f"Could not parse JSON from Gemini response: {text_out[:300]}")
            return None

        q_ur = parsed.get("question_ur")
        opts_ur = parsed.get("options_ur")
        if not isinstance(q_ur, str) or not q_ur.strip():
            print("Invalid or empty question_ur in Gemini response.")
            return None
        if not isinstance(opts_ur, dict):
            print("Invalid or missing options_ur in Gemini response.")
            return None

        normalized_opts = {}
        for opt_key in options_dict.keys():
            val = opts_ur.get(opt_key)
            if not isinstance(val, str) or not val.strip():
                print(f"Missing Urdu option for key '{opt_key}'.")
                return None
            normalized_opts[opt_key] = val.strip()

        return {"question_ur": q_ur.strip(), "options_ur": normalized_opts}
    except Exception as exc:
        print(f"Error processing Gemini response structure: {exc}")
        return None


def main() -> None:
    if not os.path.exists(QUESTIONS_FILE):
        print(f"{QUESTIONS_FILE} not found.")
        return

    questions_data = load_json(QUESTIONS_FILE, {})
    answers_data = load_json(ANSWERS_FILE, {})
    review_state = load_json(REVIEW_FILE, {"pending_ids": [], "last_updated_pkt": None})

    answer_only_keys = (
        set(answers_data.keys()) - set(questions_data.keys())
        if isinstance(answers_data, dict) and isinstance(questions_data, dict)
        else set()
    )

    pending_ids = [
        qid
        for qid in review_state.get("pending_ids", [])
        if qid in questions_data and qid not in answer_only_keys
    ]

    if not pending_ids:
        print("No pending question IDs in needs_api_review.json.")
        return

    batch = pending_ids[:MAX_API_ITEMS]
    remaining_set = set(pending_ids)
    updated_count = 0
    questions_modified = False

    for q_id in batch:
        item = questions_data.get(q_id)
        if not isinstance(item, dict) or "question" not in item or "options" not in item:
            remaining_set.discard(q_id)
            continue

        result = call_gemini_for_question(str(item["question"]), item["options"])
        if result:
            item["question_ur"] = result["question_ur"]
            item["options_ur"] = result["options_ur"]
            questions_modified = True
            updated_count += 1
            remaining_set.discard(q_id)
            print(f"Translated via API: {q_id}")
        else:
            print(f"Kept in queue due to API/parse issue: {q_id}")

        if REQUEST_DELAY > 0:
            time.sleep(REQUEST_DELAY)

    if questions_modified:
        save_json(QUESTIONS_FILE, questions_data)
        sorted_remaining = sorted(list(remaining_set))
        save_json(
            REVIEW_FILE,
            {
                "pending_ids": sorted_remaining,
                "last_updated_pkt": now_pkt_iso(),
            },
        )
    else:
        print("No questions were updated in this run; keeping review queue unchanged.")

    print(
        f"API review done. Batch size: {len(batch)}, "
        f"Updated in questions_3925.json: {updated_count}, "
        f"Remaining pending IDs: {len(remaining_set)}"
    )


if __name__ == "__main__":
    main()
