"""Version 2 selects one validated authored seed per split by canonical payload order."""
import hashlib
import json

def _zip_members(row):
    """Materialize distinct structural families from independently authored case seeds."""
    seed = row["payload"]
    label = hashlib.sha256(seed["label"].encode()).hexdigest()[:12]
    text = seed["content"]
    if row["split"] == "development":
        entries = [(f"{label}/", ""), (f"{label}/note.txt", text)]
    elif row["split"] == "transfer":
        # Implicit parent directories do not count as directory records.
        entries = [(f"{label}/résumé/notes.txt", text), (f"{label}.txt", ""), ("index.txt", text[::-1])]
    else:
        # Explicit empty and nested directory records coexist with unrelated files.
        entries = [(f"{label}/", ""), (f"{label}/été/", ""), ("unused/", ""),
                   (f"{label}/été/page.txt", text), ("meta.txt", "ç")]
    return {"members": [{"name": name, "text": value} for name, value in entries]}


def compile_zip_seeds(rows):
    def order(row):
        return json.dumps(row["payload"], ensure_ascii=True, sort_keys=True)

    result = []
    for split in ("development", "transfer", "canary"):
        seed = min((row for row in rows if row["split"] == split), key=order)
        result.append({**seed, "payload": _zip_members(seed)})
    return result
