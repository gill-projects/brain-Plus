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
    blocks = re.split(r"\n\s*\n+", content.strip())
    for block in blocks:
        id_match = re.search(
            r"(?:^|\n)\s*(?:ID|Q_ID|Question\s*ID)\s*[:\-]\s*([^\n]+)",
            block,
            re.IGNORECASE,
        )
        if not id_match:
            continue
        qid = id_match.group(1).strip()

        q_ur_match = re.search(
            r"(?:^|\n)\s*(?:Q_UR|Question_UR|Urdu\s*Question)\s*[:\-]\s*([^\n]+)",
            block,
            re.IGNORECASE,
        )
        entry = {}
        if q_ur_match:
            entry["question_ur"] = q_ur_match.group(1).strip()

        opts_ur = {}
        for opt_match in re.finditer(
            r"(?:^|\n)\s*(?:OPT_UR|Option_UR)\s+([A-Za-z0-9_]+)\s*[:\-]\s*([^\n]+)",
            block,
            re.IGNORECASE,
        ):
            opts_ur[opt_match.group(1).strip()] = opt_match.group(2).strip()

        if opts_ur:
            entry["options_ur"] = opts_ur

        if entry:
            updates[qid] = entry

    return updates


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

    total_updated = 0
    for txt_path in txt_files:
        file_updates = parse_txt_file(txt_path)
        for qid, patch in file_updates.items():
            if qid in protected_keys:
                continue
            if qid not in questions_data or not isinstance(questions_data[qid], dict):
                questions_data[qid] = {}

            if "question_ur" in patch and patch["question_ur"]:
                questions_data[qid]["question_ur"] = patch["question_ur"]
                total_updated += 1

            if "options_ur" in patch and isinstance(patch["options_ur"], dict):
                existing_opts = questions_data[qid].get("options_ur")
                if not isinstance(existing_opts, dict):
                    existing_opts = {}
                existing_opts.update(patch["options_ur"])
                questions_data[qid]["options_ur"] = existing_opts

    save_json(QUESTIONS_FILE, questions_data)
    print(f"Processed {len(txt_files)} TXT file(s). Updated items: {total_updated}")


if __name__ == "__main__":
    main()
