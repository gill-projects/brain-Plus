from datetime import datetime, timezone, timedelta
import json
import os
import time
from urllib import request, error

QUESTIONS_FILE = "questions_3925.json"
ANSWERS_FILE = "answerKeys_3925.json"
REVIEW_FILE = "needs_api_review.json"

MAX_API_ITEMS_PER_RUN = int(os.environ.get("MAX_API_ITEMS_PER_RUN", "40"))
CHUNK_SIZE = int(os.environ.get("CHUNK_SIZE", "10"))
SLEEP_BETWEEN_CALLS = float(os.environ.get("SLEEP_BETWEEN_CALLS", "3.0"))

API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
MODEL_NAME = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip()


def now_pkt_iso() -> str:
    pkt = timezone(timedelta(hours=5))
    return datetime.now(pkt).isoformat()


def load_json(path: str, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default


def save_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=True, indent=2)


def call_gemini_for_chunk(chunk_entries: list) -> dict:
    """
    chunk_entries: list of (q_id, question_en, options_en)
    Returns dict mapping q_id -> {"question_ur": ..., "options_ur": {...}}
    """
    if not API_KEY:
        raise RuntimeError("GEMINI_API_KEY secret is missing.")

    items_payload = [
        {"id": q_id, "question": q_en, "options": opts_en}
        for q_id, q_en, opts_en in chunk_entries
    ]

    prompt = (
        "Translate each multiple-choice quiz question and its options from English into clear, accurate Urdu.\n"
        "Preserve exact option keys (e.g., a, b, c, d), do not alter answer choices/order, and keep numbers/symbols clear.\n"
        "Return ONLY a JSON object mapping each 'id' to:\n"
        '{"question_ur": "...", "options_ur": {...}}\n\n'
        + json.dumps(items_payload, ensure_ascii=True)
    )

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL_NAME}:generateContent?key={API_KEY}"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }

    req = request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )

    with request.urlopen(req, timeout=60) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    text_out = (
        raw.get("candidates", [{}])[0]
        .get("content", {})
        .get("parts", [{}])[0]
        .get("text", "")
        .strip()
    )
    if not text_out:
        raise RuntimeError("Empty response from API.")

    parsed = json.loads(text_out)
    if not isinstance(parsed, dict):
        raise RuntimeError("Invalid JSON response format.")
    return parsed


def main() -> None:
    if not os.path.exists(QUESTIONS_FILE):
        print(f"{QUESTIONS_FILE} not found.")
        return

    if os.path.exists(ANSWERS_FILE):
        _ = load_json(ANSWERS_FILE, {})

    review_state = load_json(REVIEW_FILE, {"pending_ids": [], "items": {}, "last_updated_pkt": None})
    pending_ids = list(review_state.get("pending_ids", []))
    review_items = review_state.get("items", {})

    if not pending_ids:
        print("No questions in needs_api_review.json. Nothing to call.")
        return

    questions_data = load_json(QUESTIONS_FILE, {})

    to_process = []
    for q_id in pending_ids:
        if len(to_process) >= MAX_API_ITEMS_PER_RUN:
            break
        if q_id in questions_data and isinstance(questions_data[q_id], dict):
            q_item = questions_data[q_id]
            to_process.append((q_id, str(q_item.get("question", "")), dict(q_item.get("options", {}))))
        elif q_id in review_items and isinstance(review_items[q_id], dict):
            r_item = review_items[q_id]
            to_process.append((q_id, str(r_item.get("question", "")), dict(r_item.get("options", {}))))

    if not to_process:
        print("Pending IDs had no matching items. Cleaning up queue.")
        review_state["pending_ids"] = []
        review_state["last_updated_pkt"] = now_pkt_iso()
        save_json(REVIEW_FILE, review_state)
        return

    completed_ids = set()
    questions_updated = False
    rate_limited = False

    for i in range(0, len(to_process), CHUNK_SIZE):
        if rate_limited:
            break
        chunk = to_process[i : i + CHUNK_SIZE]
        translated_map = None

        for attempt in range(1, 4):
            try:
                translated_map = call_gemini_for_chunk(chunk)
                break
            except error.HTTPError as e:
                code = e.code
                body = e.read().decode("utf-8", errors="ignore")
                print(f"HTTP {code} (attempt {attempt}/3): {body[:200]}")
                if code == 429:
                    wait_s = 20 * attempt
                    print(f"Rate limit reached. Waiting {wait_s}s...")
                    time.sleep(wait_s)
                    if attempt == 3:
                        rate_limited = True
                else:
                    time.sleep(4)
                    break
            except Exception as exc:
                print(f"API error (attempt {attempt}/3): {exc}")
                time.sleep(4)

        if not translated_map:
            continue

        for q_id, _, opts_en in chunk:
            tr = translated_map.get(q_id)
            if not isinstance(tr, dict):
                continue
            q_ur = tr.get("question_ur")
            o_ur = tr.get("options_ur")
            if isinstance(q_ur, str) and q_ur.strip() and isinstance(o_ur, dict):
                clean_opts = {}
                for k in opts_en.keys():
                    val = o_ur.get(k)
                    if isinstance(val, str) and val.strip():
                        clean_opts[k] = val.strip()
                if len(clean_opts) == len(opts_en) and q_id in questions_data:
                    questions_data[q_id]["question_ur"] = q_ur.strip()
                    questions_data[q_id]["options_ur"] = clean_opts
                    completed_ids.add(q_id)
                    questions_updated = True

        if questions_updated:
            save_json(QUESTIONS_FILE, questions_data)
            questions_updated = False

        if i + CHUNK_SIZE < len(to_process) and not rate_limited:
            time.sleep(SLEEP_BETWEEN_CALLS)

    if completed_ids:
        review_state["pending_ids"] = [qid for qid in pending_ids if qid not in completed_ids]
        for qid in completed_ids:
            review_items.pop(qid, None)
        review_state["items"] = review_items

    review_state["last_updated_pkt"] = now_pkt_iso()
    save_json(REVIEW_FILE, review_state)

    print(
        f"API review run finished. Completed: {len(completed_ids)}, "
        f"Remaining in needs_api_review.json: {len(review_state['pending_ids'])}"
    )


if __name__ == "__main__":
    main()
