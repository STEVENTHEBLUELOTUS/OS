import json, sys, glob, os, collections
d = sys.argv[1]
per_clip = collections.defaultdict(lambda: collections.Counter())
reasons = collections.defaultdict(collections.Counter)
n = 0
for f in sorted(glob.glob(os.path.join(d, "g76_*.json"))):
    r = json.load(open(f)); n += 1
    for s, v in r["states"].items():
        for c in v.get("clips", []):
            per_clip[c["name"]][c["verdict"]] += 1
            for k, ch in c["checks"].items():
                if isinstance(ch, dict) and ch.get("verdict") == "FAIL":
                    reasons[c["name"]][k] += 1
    tp = r["summary"]
    per_clip["_transitions"]["pass"] += tp["transitions_pass"]; per_clip["_transitions"]["fail"] += tp["transitions_fail"]
print("builds", n)
for k in sorted(per_clip):
    print(f"{k:18s}", dict(per_clip[k]), dict(reasons.get(k, {})))
