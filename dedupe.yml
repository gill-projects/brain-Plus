import json
import re
from pathlib import Path


def normalize_text(value: str) -> str:
    cleaned = re.sub(r"\s+", " ", str(value or "")).strip()
    return cleaned


def extract_question_text(item: dict) -> str:
    if not isinstance(item, dict):
        return ""
    for key in ("question", "text", "title", "prompt"):
        if key in item and item[key]:
            return normalize_text(item[key]).lower()
    return ""


def clean_item(item: dict) -> dict:
    if not isinstance(item, dict):
        return item
    new_item = {}
    for k, v in item.items():
        if isinstance(v, str):
            new_item[k] = normalize_text(v)
        elif isinstance(v, list):
            new_item[k] = [normalize_text(x) if isinstance(x, str) else x for x in v]
        else:
            new_item[k] = v
    return new_item


def process_json_file(path: Path) -> bool:
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except Exception as e:
        print(f"Skipping {path} (invalid JSON): {e}")
        return False

    # اگر JSON کی روٹ ایک لسٹ ہے (مثلاً سوالوں کی لسٹ)
    if isinstance(data, list):
        seen = set()
        deduped = []
        for entry in data:
            cleaned = clean_item(entry)
            q_key = extract_question_text(cleaned)
            if q_key:
                if q_key in seen:
                    continue
                seen.add(q_key)
            deduped.append(cleaned)

        new_text = json.dumps(deduped, ensure_ascii=False, indent=2) + "\n"
        if new_text != raw:
            path.write_text(new_text, encoding="utf-8")
            print(f"Updated {path}: {len(data)} -> {len(deduped)} items")
            return True
        return False

    # اگر JSON کی روٹ ایک ڈکشنری ہے جس کے اندر لسٹ موجود ہے
    if isinstance(data, dict):
        changed = False
        for k, v in data.items():
            if isinstance(v, list) and v and isinstance(v[0], dict):
                seen = set()
                deduped = []
                for entry in v:
                    cleaned = clean_item(entry)
                    q_key = extract_question_text(cleaned)
                    if q_key:
                        if q_key in seen:
                            continue
                        seen.add(q_key)
                    deduped.append(cleaned)
                if len(deduped) != len(v):
                    changed = True
                data[k] = deduped
            elif isinstance(v, str):
                cleaned_str = normalize_text(v)
                if cleaned_str != v:
                    changed = True
                data[k] = cleaned_str

        new_text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        if changed or new_text != raw:
            path.write_text(new_text, encoding="utf-8")
            print(f"Updated {path}")
            return True
    return False


def main() -> None:
    updated_count = 0
    for path in sorted(Path(".").rglob("*.json")):
        parts = set(path.parts)
        if ".git" in parts or ".github" in parts or "node_modules" in parts or "build" in parts:
            continue
        if process_json_file(path):
            updated_count += 1

    print(f"Done. Total updated JSON files: {updated_count}")


if __name__ == "__main__":
    main()
