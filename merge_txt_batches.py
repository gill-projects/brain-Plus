import glob
import json
import os
import re

QUESTIONS_FILE = "questions_3925.json"
ANSWERS_FILE = "answerKeys_3925.json"
UNMERGED_JSON_FILE = "rejected_or_unmerged.json"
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
    parse_issues = []
    blocks = [b for b in re.split(r"\n\s*\n+", content.strip()) if b.strip()]
    total_blocks = len(blocks)

    for idx, block in enumerate(blocks, start=1):
        id_match = re.search(
            r"(?:^|\n)\s*(?:ID|Q_ID|Question\s*ID)\s*[:\-]\s*([^\n]+)",
            block,
            re.IGNORECASE,
        )
        if not id_match:
            print(f"[WARN] {txt_path} block #{idx}: missing ID, saved to {UNMERGED_JSON_FILE}.")
            parse_issues.append({
                "key": f"block_{idx}_no_id",
                "reason": "missing ID",
                "source_file": os.path.basename(txt_path),
                "raw_block": block.strip(),
            })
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
            print(f"[WARN] {txt_path} ID '{qid}': no valid Urdu question/options, saved to {UNMERGED_JSON_FILE}.")
            parse_issues.append({
                "key": qid,
                "reason": "no valid Urdu question or options",
                "source_file": os.path.basename(txt_path),
                "raw_block": block.strip(),
            })
            continue

        entry["_source_file"] = os.path.basename(txt_path)
        updates[qid] = entry

    return updates, total_blocks, parse_issues


def main():
    questions_data = load_json(QUESTIONS_FILE, {})
    answers_data = load_json(ANSWERS_FILE, {})
    unmerged_data = load_json(UNMERGED_JSON_FILE, {})
    if not isinstance(unmerged_data, dict):
        unmerged_data = {}

    answer_only_keys = (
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
    total_updated = 0
    total_added_new_ids = 0
    skipped_already_done = 0
    saved_unmerged = 0

    for txt_path in txt_files:
        file_updates, file_blocks, parse_issues = parse_txt_file(txt_path)
        grand_total_blocks += file_blocks

        for issue in parse_issues:
            unmerged_data[issue["key"]] = {
                "reason": issue["reason"],
                "source_file": issue["source_file"],
                "raw_block": issue["raw_block"],
            }
            saved_unmerged += 1

        for qid, patch in file_updates.items():
            # کسی بھی صورت answer keys کو نہیں چھیڑنا
            if qid in answer_only_keys:
                print(f"[PROTECTED] '{qid}' is answer-only, saved to {UNMERGED_JSON_FILE}.")
                unmerged_data[qid] = {
                    "reason": "protected answer key",
                    "source_file": patch.get("_source_file", os.path.basename(txt_path)),
                    "question_ur": patch.get("question_ur", ""),
                    "options_ur": patch.get("options_ur", {}),
                }
                saved_unmerged += 1
                continue

            is_new_id = qid not in questions_data or not isinstance(questions_data[qid], dict)
            if is_new_id:
                questions_data[qid] = {}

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
                if is_new_id:
                    total_added_new_ids += 1
                else:
                    total_updated += 1

    save_json(QUESTIONS_FILE, questions_data)
    if saved_unmerged > 0 or os.path.exists(UNMERGED_JSON_FILE):
        save_json(UNMERGED_JSON_FILE, unmerged_data)

    print(
        f"Files: {len(txt_files)} | Total blocks: {grand_total_blocks} | "
        f"Updated existing: {total_updated} | Added new IDs: {total_added_new_ids} | "
        f"Saved to {UNMERGED_JSON_FILE}: {saved_unmerged} | "
        f"Skipped (already had Urdu): {skipped_already_done}"
    )


if __name__ == "__main__":
    main()
