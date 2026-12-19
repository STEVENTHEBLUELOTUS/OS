import json, sys, glob, os, collections
d = sys.argv[1]
rows = []
agg = collections.Counter()
fails = collections.Counter()
for f in sorted(glob.glob(os.path.join(d, "g76_*.json"))):
    r = json.load(open(f))
    sha = os.path.basename(f)[4:16]
    st = {}
    for s, v in (r.get("states") or {}).items():
        st[s] = v.get("verdict") if isinstance(v, dict) else v
    clips = r.get("clips") or {}
    rows.append((sha, r.get("verdict"), st, {k: (v.get("verdict"), v.get("fail_reasons") or v.get("reasons")) for k, v in clips.items()} if isinstance(clips, dict) else None))
for sha, v, st, cl in rows[:3]:
    print(sha, v, st)
    print(json.dumps(cl, indent=0)[:1500])
print(len(rows))
