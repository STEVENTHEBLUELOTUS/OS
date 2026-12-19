"""Summary of an anchors JSON without its big arrays (plate f, give_way). python3 -I anchors_summary.py ANCHORS.json LABEL OUT.json"""
import hashlib, json, sys
from pathlib import Path
src, label, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
raw = src.read_bytes()
a = json.loads(raw)
BIG = ("f", "give_way")
s = {"file": label, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
s.update({k: v for k, v in a.items() if k != "tiles"})
s["tiles"] = {}
for name, t in a["tiles"].items():
    p = t["plate"]
    row = {k: v for k, v in p.items() if k not in BIG}
    row["island_instances_over"] = t.get("island_instances_over")
    row["island_instances_hidden"] = t.get("island_instances_hidden")
    s["tiles"][name] = row
out.write_text(json.dumps(s, indent=1) + "\n")
print(out, len(out.read_bytes()), "bytes")
