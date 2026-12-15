import glob
import json
import os
import re

QUESTIONS_FILE = "questions_3925.json"
ANSWERS_FILE = "answerKeys_3925.json"
BATCHES_DIR = "batches"


def load_json(path, default):
    if not os.path.exists(path):
        return default
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def parse_txt_file(txt_path):
    with open(txt_path, "r", encoding="utf-8") as f:
        content = f.read()

    updates = {}
    blocks = [b for b in re.split(r"\n\s*\n+", content.strip()) if b.strip()]
    total_blocks = len(blocks)
    skipped_in_parse = 0

    for idx, block in enumerate(blocks, start=1):
        id_match = re.search(
            r"(?:^|\n)\s*(?:ID|Q_ID|Question\s*ID)\s*[:\-]\s*([^\n]+)",
            block,
            re.IGNORECASE,
        )
        if not id_match:
            print(f"[WARN] {txt_path} block #{idx}: missing ID, skipped.")
            skipped_in_parse += 1
            continue

        qid = id_match.group(1).strip()

        q_ur_match = re.search(
            r"(?:^|\n)\s*(?:Q_UR|Question_UR|Urdu\s*Question)\s*[:\-]\s*([^\n]+)",
            block,
            re.IGNORECASE,
        )
        entry = {}
        if q_ur_match and q_ur_match.group(1).strip():
            entry["question_ur"] = q_ur_match.group(1).strip()

        opts_ur = {}
        for opt_match in re.finditer(
            r"(?:^|\n)\s*(?:OPT_UR|Option_UR)\s+([A-Za-z0-9_]+)\s*[:\-]\s*([^\n]+)",
            block,
            re.IGNORECASE,
        ):
            opt_key = opt_match.group(1).strip()
            opt_val = opt_match.group(2).strip()
            if opt_key and opt_val:
                opts_ur[opt_key] = opt_val

        if opts_ur:
            entry["options_ur"] = opts_ur

        if not entry:
            print(f"[WARN] {txt_path} ID '{qid}': no valid Urdu question or options found, skipped.")
            skipped_in_parse += 1
            continue

        updates[qid] = entry

    return updates, total_blocks, skipped_in_parse


def main():
    questions_data = load_json(QUESTIONS_FILE, {})
    answers_data = load_json(ANSWERS_FILE, {})
    protected_keys = (
        set(answers_data.keys()) - set(questions_data.keys())
        if isinstance(answers_data, dict) and isinstance(questions_data, dict)
        else set()
    )

    pattern = os.path.join(BATCHES_DIR, "*.txt")
    txt_files = sorted(glob.glob(pattern))

    if not txt_files:
        print(f"No .txt files found in '{BATCHES_DIR}/'.")
        return

    grand_total_blocks = 0
    grand_parse_skipped = 0
    total_updated = 0
    skipped_already_done = 0
    skipped_missing_id = 0
    skipped_protected = 0

    for txt_path in txt_files:
        file_updates, file_blocks, file_parse_skipped = parse_txt_file(txt_path)
        grand_total_blocks += file_blocks
        grand_parse_skipped += file_parse_skipped

        for qid, patch in file_updates.items():
            if qid in protected_keys:
                print(f"[SKIP] '{qid}' is protected by answer keys.")
                skipped_protected += 1
                continue

            if qid not in questions_data or not isinstance(questions_data[qid], dict):
                print(f"[WARN] '{qid}' not found in {QUESTIONS_FILE}, skipped.")
                skipped_missing_id += 1
                continue

            existing_item = questions_data[qid]

            has_existing_q_ur = (
                isinstance(existing_item.get("question_ur"), str)
                and existing_item["question_ur"].strip() != ""
            )
            has_existing_opts_ur = (
                isinstance(existing_item.get("options_ur"), dict)
                and len(existing_item["options_ur"]) > 0
            )

            if has_existing_q_ur or has_existing_opts_ur:
                skipped_already_done += 1
                continue

            valid_orig_opts = (
                set(existing_item["options"].keys())
                if isinstance(existing_item.get("options"), dict)
                else set()
            )

            item_changed = False
            if "question_ur" in patch and patch["question_ur"]:
                existing_item["question_ur"] = patch["question_ur"]
                item_changed = True

            if "options_ur" in patch and isinstance(patch["options_ur"], dict):
                filtered_opts = {
                    k: v
                    for k, v in patch["options_ur"].items()
                    if (not valid_orig_opts or k in valid_orig_opts) and str(v).strip()
                }
                if filtered_opts:
                    existing_item["options_ur"] = filtered_opts
                    item_changed = True

            if item_changed:
                total_updated += 1

    save_json(QUESTIONS_FILE, questions_data)
    print(
        f"Files: {len(txt_files)} | Total blocks: {grand_total_blocks} | "
        f"Newly updated: {total_updated} | "
        f"Skipped (already had Urdu): {skipped_already_done} | "
        f"Skipped (parse/invalid/missing ID): {grand_parse_skipped + skipped_missing_id + skipped_protected}"
    )


if __name__ == "__main__":
    main()
