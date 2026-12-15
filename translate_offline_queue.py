from datetime import datetime, timezone, timedelta
import json
import os
import re
import time
from deep_translator import GoogleTranslator

QUESTIONS_FILE = "questions_3925.json"
ANSWERS_FILE = "answerKeys_3925.json"
REVIEW_FILE = "needs_api_review.json"

MAX_ITEMS_PER_RUN = int(os.environ.get("MAX_ITEMS_PER_RUN", "50"))
REQUEST_DELAY = float(os.environ.get("REQUEST_DELAY", "0.5"))


def now_pkt_iso() -> str:
    pkt = timezone(timedelta(hours=5))
    return datetime.now(pkt).isoformat()


def load_json(path: str, default):
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as exc:
            print(f"[OFFLINE ERROR] Could not read {path}: {exc}")
    return default


def save_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def get_valid_question_ids(questions_data: dict, answers_data: dict) -> set:
    answer_only_keys = (
        set(answers_data.keys()) - set(questions_data.keys())
        if isinstance(answers_data, dict) and isinstance(questions_data, dict)
        else set()
    )
    valid_ids = set()
    for q_id, item in questions_data.items():
        if q_id in answer_only_keys:
            continue
        if isinstance(item, dict) and "question" in item and "options" in item:
            valid_ids.add(q_id)
    return valid_ids


def has_complete_urdu(item: dict) -> bool:
    if not isinstance(item, dict) or "question" not in item or "options" not in item:
        return True
    q_ur = item.get("question_ur")
    opts_ur = item.get("options_ur")
    if not isinstance(q_ur, str) or not q_ur.strip():
        return False
    if not isinstance(opts_ur, dict) or not item["options"]:
        return False
    for k in item["options"].keys():
        v = opts_ur.get(k)
        if not isinstance(v, str) or not v.strip():
            return False
    return True


def is_pure_number_or_symbol(text: str) -> bool:
    return bool(re.fullmatch(r"[0-9\.\+\-\×\*\/\=\(\)\s%°]+", text.strip()))


def translate_to_urdu(text: str, translator: GoogleTranslator, label: str = "text"):
    cleaned = str(text).strip()
    if not cleaned:
        print(f"[OFFLINE WARN] Empty {label}, skipping.")
        return None, False
    if is_pure_number_or_symbol(cleaned):
        return cleaned, True

    for attempt in range(1, 3):
        try:
            translated = translator.translate(cleaned)
            if REQUEST_DELAY > 0:
                time.sleep(REQUEST_DELAY)
            if isinstance(translated, str) and translated.strip():
                return translated.strip(), True
            print(f"[OFFLINE WARN] Empty translation returned for {label}: {cleaned[:60]!r}")
            return None, False
        except Exception as exc:
            print(f"[OFFLINE ERROR] Attempt {attempt} failed on {label}: {type(exc).__name__}: {exc}")
            if attempt < 2:
                time.sleep(1.5)
    return None, False


def main() -> None:
    if not os.path.exists(QUESTIONS_FILE):
        print(f"[OFFLINE ERROR] {QUESTIONS_FILE} not found.")
        return

    questions_data = load_json(QUESTIONS_FILE, {})
    answers_data = load_json(ANSWERS_FILE, {})
    if not isinstance(questions_data, dict):
        print(f"[OFFLINE ERROR] {QUESTIONS_FILE} is not a valid JSON object.")
        return

    valid_q_ids = get_valid_question_ids(questions_data, answers_data)

    review_state = load_json(REVIEW_FILE, {"pending_ids": [], "last_updated_pkt": None})
    pending_set = {
        qid for qid in review_state.get("pending_ids", []) if qid in valid_q_ids
    }

    translator = GoogleTranslator(source="en", target="ur")

    processed_count = 0
    offline_done = 0
    queued_for_api = 0
    questions_modified = False

    for q_id, item in questions_data.items():
        if q_id not in valid_q_ids:
            continue
        if processed_count >= MAX_ITEMS_PER_RUN:
            break
        if has_complete_urdu(item):
            pending_set.discard(q_id)
            continue

        processed_count += 1
        q_en = str(item.get("question", "")).strip()
        opts_en = item.get("options", {})

        q_ur, q_ok = translate_to_urdu(q_en, translator, label=f"{q_id}:question")
        opts_ur = {}
        all_opts_ok = isinstance(opts_en, dict) and len(opts_en) > 0

        if not all_opts_ok:
            print(f"[OFFLINE WARN] {q_id} has invalid or empty options.")

        if q_ok and all_opts_ok:
            for k, v in opts_en.items():
                v_ur, v_ok = translate_to_urdu(str(v), translator, label=f"{q_id}:option:{k}")
                if not v_ok:
                    all_opts_ok = False
                    break
                opts_ur[k] = v_ur

        if q_ok and all_opts_ok and q_ur:
            item["question_ur"] = q_ur
            item["options_ur"] = opts_ur
            questions_modified = True
            offline_done += 1
            pending_set.discard(q_id)
            print(f"[OFFLINE OK] Translated {q_id}")
        else:
            pending_set.add(q_id)
            queued_for_api += 1
            print(f"[OFFLINE QUEUED] Sent {q_id} to {REVIEW_FILE}")

    if questions_modified:
        save_json(QUESTIONS_FILE, questions_data)

    clean_pending_ids = sorted(list(pending_set & valid_q_ids))
    review_state = {
        "pending_ids": clean_pending_ids,
        "last_updated_pkt": now_pkt_iso(),
    }
    save_json(REVIEW_FILE, review_state)

    print(
        f"[OFFLINE SUMMARY] Checked: {processed_count}, "
        f"Translated offline: {offline_done}, Queued for API: {queued_for_api}, "
        f"Total pending IDs: {len(clean_pending_ids)}"
    )


if __name__ == "__main__":
    main()
