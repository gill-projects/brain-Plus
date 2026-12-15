from datetime import datetime, timezone, timedelta
import json
import os
import re
import time
from deep_translator import GoogleTranslator

QUESTIONS_FILE = "questions_3925.json"
ANSWERS_FILE = "answerKeys_3925.json"
REVIEW_FILE = "needs_api_review.json"

MAX_ITEMS_PER_RUN = int(os.environ.get("MAX_ITEMS_PER_RUN", "20"))
REQUEST_DELAY = float(os.environ.get("REQUEST_DELAY", "1.5"))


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


def translate_texts_batch(texts: list, translator: GoogleTranslator, label: str = "batch"):
    if not texts:
        return []

    cleaned_list = [str(t).strip() for t in texts]
    results = [None] * len(cleaned_list)
    to_translate_indices = []
    to_translate_payload = []

    for idx, txt in enumerate(cleaned_list):
        if not txt:
            print(f"[OFFLINE WARN] Empty item in {label} at index {idx}.")
            return None
        if is_pure_number_or_symbol(txt):
            results[idx] = txt
        else:
            to_translate_indices.append(idx)
            to_translate_payload.append(txt)

    if not to_translate_payload:
        return results

    for attempt in range(1, 3):
        try:
            if hasattr(translator, "translate_batch"):
                translated_items = translator.translate_batch(to_translate_payload)
            else:
                translated_items = [translator.translate(x) for x in to_translate_payload]

            if REQUEST_DELAY > 0:
                time.sleep(REQUEST_DELAY)

            if not isinstance(translated_items, list) or len(translated_items) != len(to_translate_payload):
                print(f"[OFFLINE WARN] Batch size mismatch on {label}.")
                return None

            for idx, tr in zip(to_translate_indices, translated_items):
                if not isinstance(tr, str) or not tr.strip():
                    print(f"[OFFLINE WARN] Empty translation in {label} for item {idx}.")
                    return None
                results[idx] = tr.strip()

            return results
        except Exception as exc:
            print(f"[OFFLINE ERROR] Attempt {attempt} failed on {label}: {type(exc).__name__}: {exc}")
            if attempt < 2:
                time.sleep(3.0)

    return None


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

        if not isinstance(opts_en, dict) or len(opts_en) == 0:
            print(f"[OFFLINE WARN] {q_id} has invalid or empty options.")
            pending_set.add(q_id)
            queued_for_api += 1
            print(f"[OFFLINE QUEUED] Sent {q_id} to {REVIEW_FILE}")
            continue

        opt_keys = list(opts_en.keys())
        bundle = [q_en] + [str(opts_en[k]).strip() for k in opt_keys]

        translated_bundle = translate_texts_batch(bundle, translator, label=q_id)
        if translated_bundle and len(translated_bundle) == len(bundle):
            item["question_ur"] = translated_bundle[0]
            item["options_ur"] = {
                k: translated_bundle[i + 1] for i, k in enumerate(opt_keys)
            }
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
