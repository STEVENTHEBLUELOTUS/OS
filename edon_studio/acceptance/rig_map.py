"""UAL65 <-> Meshy SmartRig joint map (V9.10.2, Steven 12-19: AgentGPT's SmartRig biped and its clips are to run through
the UAL65 pipeline). SmartRig names its joints the Mixamo way (mixamorig:Hips ... mixamorig:RightToe_End, plus
headfront); the UAL65 production template (what every Edon rig and clip uses) names them root, pelvis, spine_01 ...
ball_leaf_r. This tool maps one onto the other by explicit rules, never by skin index (SmartRig lists the left hand's
fingers Thumb, Pinky, Index, Middle, Ring and the right hand's Thumb, Pinky, Index, Ring, Middle) and never by fuzzy
matching:
- a source name equal to a target name (case aside) maps to it (a UAL65 rig maps onto itself);
- Mixamo names (prefix mixamorig:, mixamorig1: ... dropped): Hips pelvis, Spine/Spine1/Spine2 spine_01/02/03, Neck
  neck_01, Head Head, {Left,Right}{Shoulder,Arm,ForeArm,Hand} clavicle/upperarm/lowerarm/hand_{l,r},
  {Left,Right}{UpLeg,Leg,Foot,ToeBase,Toe_End} thigh/calf/foot/ball/ball_leaf_{l,r},
  {Left,Right}Hand{Thumb,Index,Middle,Ring,Pinky}{1,2,3} {finger}_0{n}_{l,r} and ...4 {finger}_04_leaf_{l,r}.
Statuses: MATCH (one source joint for a target joint), UNMATCHED (a target joint no source joint maps to), EXTRA (a
source joint with no target joint), AMBIGUOUS (two or more source joints for one target joint).
With both rigs as GLBs it also checks, per MATCH: the parent (the nearest matched ancestors map onto each other),
the side (a _l/_r joint on the same side of the hips as in the target; both rigs facing +Z as glTF has it), the
segment (length from the matched parent / stature, reported against the target's; flagged past --len-tol, a warning:
bodies differ) and the source joint's vertex influences (0 = a marker, not a deform joint).
With a names list (a relay while the GLB is not here) the rows are names only: those checks are NOT RUN and the
source is REPORTED.
The report also names the source joint for each locomotion landmark: hips, head, hands, feet, toes and thighs, which
are the seat, handlebar, pedal and waterline contacts. It gives the matching --joint options for
acceptance/locomotion_test.py.

  python3 -I edon_studio/acceptance/rig_map.py TARGET SOURCE --out REPORT.json [--md TABLE.md] [--len-tol 0.25]
  python3 -I edon_studio/acceptance/rig_map.py --template-json OUT.json RIG.glb [RIG.glb ...]

TARGET: a UAL65 rig GLB or a template joints JSON (--template-json writes one from rigs that agree on every name,
order and parent). SOURCE: a GLB, or a names list (.txt lines "NN name", # comments; or .json: a list of names or
{"joints": [...]}). Exit 0 written, 2 usage, 3 an AMBIGUOUS row or a failed parent/side check.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))     # edon_anim etc.; -I leaves the folder off
import numpy as np  # noqa: E402

FORMAT = "edon-rig-map/1"
LIMB = {"Shoulder": "clavicle", "Arm": "upperarm", "ForeArm": "lowerarm", "Hand": "hand", "UpLeg": "thigh",
        "Leg": "calf", "Foot": "foot", "ToeBase": "ball", "Toe_End": "ball_leaf"}
TRUNK = {"hips": "pelvis", "spine": "spine_01", "spine1": "spine_02", "spine2": "spine_03", "neck": "neck_01",
         "head": "head"}
FINGERS = ("Thumb", "Index", "Middle", "Ring", "Pinky")
NOTES = {
    "pelvis": "root motion: SmartRig carries it on Hips; the retarget splits it into root (Hips on the floor) and pelvis",
    "root": "UAL65 floor root: no SmartRig joint; made from Hips (its floor projection) in the retarget",
    "HeadTop_End": "leaf marker: UAL65 has no head leaf; not a deform joint",
    "headfront": "no UAL65 counterpart: keep it in the source skin (no delete, no renumbering), leave it out of the "
                 "deformation map",
    "leaf": "leaf on both sides: bone aim and length only, no weights expected",
}


# Locomotion landmarks (acceptance/locomotion_test.py --joint KEY=NODE) and the UAL65 joint each one is.
CONTACTS = (("hips", "pelvis", "seat / saddle; swim body; root motion"), ("head", "Head", "waterline (head above)"),
            ("hand_l", "hand_l", "handlebar / reins"), ("hand_r", "hand_r", "handlebar / reins"),
            ("foot_l", "foot_l", "pedal / stirrup; foot slide"), ("foot_r", "foot_r", "pedal / stirrup; foot slide"),
            ("toe_l", "ball_l", "foot slide (toe contact)"), ("toe_r", "ball_r", "foot slide (toe contact)"),
            ("thigh_l", "thigh_l", "seat rays"), ("thigh_r", "thigh_r", "seat rays"))


class MapRefused(ValueError):
    pass


def sha256(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def canonical(name: str) -> str | None:
    """The UAL65 template name (lower case) a Mixamo-style name stands for, or None."""
    n = re.sub(r"^mixamorig\d*[:_]?", "", name, flags=re.I)
    if n.lower() in TRUNK:
        return TRUNK[n.lower()]
    m = re.fullmatch(r"(Left|Right)Hand(Thumb|Index|Middle|Ring|Pinky)([1-4])", n)
    if m:
        side, f, k = m.group(1)[0].lower(), m.group(2).lower(), int(m.group(3))
        return f"{f}_04_leaf_{side}" if k == 4 else f"{f}_0{k}_{side}"
    m = re.fullmatch(r"(Left|Right)(Shoulder|Arm|ForeArm|Hand|UpLeg|Leg|Foot|ToeBase|Toe_End)", n)
    if m:
        return f"{LIMB[m.group(2)]}_{m.group(1)[0].lower()}"
    return None


def rig_from_glb(path: Path) -> dict:
    """Joints of a skinned GLB: names, nearest joint parent, bind positions, stature, influences per joint."""
    from edon_anim import Rig
    raw = Path(path).read_bytes()
    r = Rig(raw)
    pos = r.bind[:, :3, 3]
    infl = np.zeros(len(r.joints), int)
    used = r.W > 1e-6
    for k in range(r.J.shape[1]):
        np.add.at(infl, r.J[used[:, k], k], 1)
    return {"file": Path(path).name, "sha256": hashlib.sha256(raw).hexdigest(), "kind": "glb",
            "names": list(r.joint_names), "parent": [int(p) for p in r.joint_parent], "pos": pos.tolist(),
            "height": r.height, "influences": [int(v) for v in infl], "vertices": int(len(r.P))}


def rig_from_names(path: Path) -> dict:
    p = Path(path)
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() == ".json":
        d = json.loads(text)
        js = d.get("joints", d) if isinstance(d, dict) else d
        names = [j["name"] if isinstance(j, dict) else str(j) for j in js]
        parent = None
        if all(isinstance(j, dict) and "parent" in j for j in js):
            idx = {n: i for i, n in enumerate(names)}
            parent = [idx.get(j["parent"], -1) if j["parent"] is not None else -1 for j in js]
            if any(j["parent"] is not None and j["parent"] not in idx for j in js):
                raise MapRefused(f"{p.name}: a parent is not in the joint list")
        kind = "template_json" if parent is not None else "names"
    else:
        names, parent, kind = [], None, "names"
        for line in text.splitlines():
            line = line.split("#", 1)[0].strip()
            if not line:
                continue
            m = re.fullmatch(r"(\d+)\s+(\S+)", line)
            if not m or int(m.group(1)) != len(names):
                raise MapRefused(f"{p.name}: '{line}' is not the next 'NN name' line")
            names.append(m.group(2))
    if len(set(names)) != len(names):
        raise MapRefused(f"{p.name}: joint names are not unique")
    return {"file": p.name, "sha256": sha256(p), "kind": kind, "names": names, "parent": parent, "pos": None,
            "height": None, "influences": None}


def load(path) -> dict:
    p = Path(path)
    with open(p, "rb") as fh:
        head = fh.read(4)
    return rig_from_glb(p) if head == b"glTF" else rig_from_names(p)


def _mapped_ancestor(rig, k, mapped):
    a = rig["parent"][k] if rig["parent"] is not None else -1
    while a >= 0 and a not in mapped:
        a = rig["parent"][a]
    return a


def map_rigs(target: dict, source: dict, len_tol: float = 0.25) -> dict:
    tl = {n.lower(): i for i, n in enumerate(target["names"])}
    if len(tl) != len(target["names"]):
        raise MapRefused("target joint names differ only in case")
    to = {}                                                  # source index -> target index
    for s, name in enumerate(source["names"]):
        t = tl.get(name.lower())
        if t is None:
            c = canonical(name)
            t = tl.get(c) if c else None
        if t is not None:
            to[s] = t
    by_t = {}
    for s, t in to.items():
        by_t.setdefault(t, []).append(s)
    match = {by_t[t][0]: t for t in by_t if len(by_t[t]) == 1}     # source -> target, one to one
    back = {t: s for s, t in match.items()}
    rows = []
    geo = source["pos"] is not None and target["pos"] is not None
    hier = source["parent"] is not None and target["parent"] is not None

    th = tl.get("pelvis")                                   # the side check measures x from the hips
    sh = back.get(th) if th is not None else None
    for t, tname in enumerate(target["names"]):
        srcs = by_t.get(t, [])
        row = {"target": tname, "target_index": t, "source": None, "source_index": None}
        if len(srcs) > 1:
            row.update(status="AMBIGUOUS", candidates=[source["names"][s] for s in srcs])
        elif not srcs:
            row.update(status="UNMATCHED")
        else:
            s = srcs[0]
            row.update(status="MATCH", source=source["names"][s], source_index=s)
            if hier:
                sa, ta = _mapped_ancestor(source, s, match), _mapped_ancestor(target, t, back)
                row["parent_ok"] = (sa < 0 and ta < 0) or (sa >= 0 and match.get(sa) == ta)
                row["parent"] = [source["names"][sa] if sa >= 0 else None, target["names"][ta] if ta >= 0 else None]
            if geo:
                if tname[-2:] in ("_l", "_r") and th is not None and sh is not None:
                    xs = source["pos"][s][0] - source["pos"][sh][0]
                    xt = target["pos"][t][0] - target["pos"][th][0]
                    row["side_ok"] = bool(np.sign(xs) == np.sign(xt)) if abs(xs) > 1e-6 and abs(xt) > 1e-6 else None
                sa, ta = _mapped_ancestor(source, s, match), _mapped_ancestor(target, t, back)
                if sa >= 0 and ta >= 0:
                    ls = float(np.linalg.norm(np.subtract(source["pos"][s], source["pos"][sa]))) / source["height"]
                    lt = float(np.linalg.norm(np.subtract(target["pos"][t], target["pos"][ta]))) / target["height"]
                    row["segment_per_stature"] = [round(ls, 4), round(lt, 4)]
                    row["segment_flag"] = bool(lt > 1e-6 and abs(ls - lt) / lt > len_tol)
            if source["influences"] is not None:
                row["source_influences"] = source["influences"][s]
        rows.append(row)
    for s, sname in enumerate(source["names"]):
        if s not in to:
            rows.append({"target": None, "target_index": None, "source": sname, "source_index": s, "status": "EXTRA",
                         **({"source_influences": source["influences"][s]} if source["influences"] is not None else {})})
    for r in rows:
        key = r["target"] or r["source"]
        if key in NOTES:
            r["note"] = NOTES[key]
        elif r["source"] and re.sub(r"^mixamorig\d*[:_]?", "", r["source"]) in NOTES:
            r["note"] = NOTES[re.sub(r"^mixamorig\d*[:_]?", "", r["source"])]
        elif r["target"] and "leaf" in r["target"]:
            r["note"] = NOTES["leaf"]
    counts = {k: sum(1 for r in rows if r["status"] == k) for k in ("MATCH", "UNMATCHED", "EXTRA", "AMBIGUOUS")}
    checks = {"parent": "NOT RUN" if not hier else sum(1 for r in rows if r.get("parent_ok") is False),
              "side": "NOT RUN" if not geo else sum(1 for r in rows if r.get("side_ok") is False),
              "segment_flags": "NOT RUN" if not geo else sum(1 for r in rows if r.get("segment_flag")),
              "influences": "NOT RUN" if source["influences"] is None else "measured"}
    markers = ([r["source"] for r in rows if r.get("source_influences") == 0] if source["influences"] is not None
               else "NOT RUN")
    ok = counts["AMBIGUOUS"] == 0 and checks["parent"] in (0, "NOT RUN") and checks["side"] in (0, "NOT RUN")
    contacts = []
    for key, tname, use in CONTACTS:
        t = tl.get(tname.lower())
        s = back.get(t) if t is not None else None
        contacts.append({"landmark": key, "target": tname, "use": use, "source_index": s,
                         "source": source["names"][s] if s is not None else None})
    joint_args = " ".join(f"--joint {c['landmark']}={c['source']}" for c in contacts if c["source"])
    return {"format": FORMAT, "verdict": "MAPPED" if ok else "REFUSED", "counts": counts, "checks": checks,
            "source_markers_no_influence": markers, "contacts": contacts, "locomotion_joint_args": joint_args,
            "target": {k: target[k] for k in ("file", "sha256", "kind")} | {"joints": len(target["names"])},
            "source": {k: source[k] for k in ("file", "sha256", "kind")} | {"joints": len(source["names"])},
            "rows": rows}


def markdown(rep: dict) -> str:
    out = [f"| # | UAL65 (target) | SmartRig / source | status | checks | note |", "|---|---|---|---|---|---|"]
    for r in rep["rows"]:
        ck = []
        if "parent_ok" in r:
            ck.append("parent ok" if r["parent_ok"] else f"PARENT {r['parent'][0]} vs {r['parent'][1]}")
        if r.get("side_ok") is False:
            ck.append("SIDE")
        if r.get("segment_flag"):
            ck.append(f"segment {r['segment_per_stature'][0]} vs {r['segment_per_stature'][1]}")
        if "source_influences" in r:
            ck.append(f"{r['source_influences']} vertices")
        idx = r["target_index"] if r["target_index"] is not None else ""
        src = (f"{r['source_index']:02d} {r['source']}" if r["source"] else
               ", ".join(r.get("candidates", [])) if r["status"] == "AMBIGUOUS" else "")
        out.append(f"| {idx} | {r['target'] or ''} | {src} | {r['status']} | {'; '.join(ck)} | {r.get('note', '')} |")
    if rep.get("contacts"):
        out += ["", "| locomotion landmark | UAL65 | source | used for |", "|---|---|---|---|"]
        for c in rep["contacts"]:
            src = f"{c['source_index']:02d} {c['source']}" if c["source"] else "MISSING"
            out.append(f"| {c['landmark']} | {c['target']} | {src} | {c['use']} |")
        out += ["", f"locomotion_test.py options: `{rep['locomotion_joint_args']}`"]
    return "\n".join(out) + "\n"


def template_json(rigs: list) -> dict:
    """The joint names and parents the given UAL65 rigs agree on (refused if any name, order or parent differs)."""
    ref = None
    for g in rigs:
        r = rig_from_glb(Path(g))
        jp = [r["names"][p] if p >= 0 else None for p in r["parent"]]
        if ref is None:
            ref = (r["names"], jp)
        elif (r["names"], jp) != ref:
            raise MapRefused(f"{Path(g).name}: joint names, order or parents differ from the first rig's")
    return {"format": "edon-ual65-template-joints/1", "joints": [{"name": n, "parent": p} for n, p in zip(*ref)],
            "read_from_sha256": [sha256(Path(g)) for g in rigs],
            "note": "joint names, order and nearest joint parents as the given rigs' skins hold them"}


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    try:
        if a[:1] == ["--template-json"]:
            if len(a) < 3:
                raise IndexError
            Path(a[1]).write_text(json.dumps(template_json(a[2:]), indent=1), encoding="utf-8")
            print(f"RIG_MAP template joints from {len(a) - 2} rig(s) written to {a[1]}")
            return 0
        out = a[a.index("--out") + 1]
        md = a[a.index("--md") + 1] if "--md" in a else None
        tol = float(a[a.index("--len-tol") + 1]) if "--len-tol" in a else 0.25
        pos = [x for i, x in enumerate(a) if not x.startswith("--") and (i == 0 or a[i - 1] not in ("--out", "--md", "--len-tol"))]
        if len(pos) != 2:
            raise IndexError
    except (IndexError, ValueError):
        print(__doc__)
        return 2
    try:
        rep = map_rigs(load(pos[0]), load(pos[1]), tol)
    except (MapRefused, OSError, ValueError) as e:
        print(f"RIG_MAP REFUSED: {e}")
        return 3
    Path(out).write_text(json.dumps(rep, indent=1), encoding="utf-8")
    if md:
        Path(md).write_text(markdown(rep), encoding="utf-8")
    print(f"RIG_MAP {rep['verdict']} {rep['counts']} checks {rep['checks']} markers {rep['source_markers_no_influence']}")
    return 0 if rep["verdict"] == "MAPPED" else 3


if __name__ == "__main__":
    sys.exit(main())
