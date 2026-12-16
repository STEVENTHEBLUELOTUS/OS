"""V9.8 back/arms/shoulders evidence on the SYNTHETIC fixture (tests/shoulder_synth.py).

  python3 -I acceptance/shoulder_fixture_report.py OUT_DIR [--ablations] [--heat HEAT.npz]

Builds the fixture's rig the way each pipeline version would, from the same mesh and the same bone heat:
- plain_hardcut: Sofia's V9.3 path (top-4 "plain" chosen by the screen, far influences cut hard and refilled);
- continuous_hardcut: the elders' V9.3 path (top-4 "continuous");
- smooth_hardcut, continuous_fade: one change each;
- smooth_fade: the V9.8 default (edon_fit_rig.py: --top4 smooth --far-fade 0.05);
and the untruncated skin each one cuts down to four bones ("dense": every bone the heat path leaves, up to 10 per
vertex), which is what the weights mean before the four-bone limit. Every rig is measured by
acceptance/fluidity_audit.py (regions: back, shoulders, upper arms, elbows, forearms), plus how far its poses land
from the dense skin's and from their own mirror image in the mirrored clips. --ablations adds the joint blends that
were tried and rejected (shoulder and wrist blends), the elbow widths, and other smooth top-4 radii and no skeleton
tie-break.
--heat: Blender's bone heat for the same mesh instead of the fixture's numpy heat (the production path: the
fixture's static GLB -> edon_fit_rig.py --smooth 0 -> blender_heat_weights.py; see the V9.8 README).
Writes OUT_DIR/shoulder_fixture_report.json and .md, and the GLBs. Synthetic: a capsule figure, not Sofia's mesh.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent), str(HERE.parent / "tests")]
import edon_anim as ea  # noqa: E402
import edon_fit_rig as fr  # noqa: E402
import fluidity_audit as fa  # noqa: E402
import shoulder_synth as ss  # noqa: E402

VARIANTS = [  # (key, top4, far_fade, label)
    ("plain_hardcut", "plain", 0.0, "V9.3 Sofia: plain top-4, hard far cut"),
    ("continuous_hardcut", "continuous", 0.0, "V9.3 elders: continuous top-4, hard far cut"),
    ("smooth_hardcut", "smooth", 0.0, "smooth top-4 only"),
    ("continuous_fade", "continuous", fr.FAR_FADE, "far fade only (continuous top-4)"),
    ("smooth_fade", "smooth", fr.FAR_FADE, "V9.8 default: smooth top-4 + far fade"),
]
MIRRORED = ("TPose", "ArmsRaise", "ArmsForward", "ElbowBend", "ForearmTwist", "SpineBend", "Shrug")
REGIONS = ("back", "shoulder_l", "shoulder_r", "upperarm_l", "upperarm_r", "elbow_l", "elbow_r", "forearm_l",
           "forearm_r")
KEYS = ("inverted", "collapsed", "thickness_p5", "thickness_mean_min", "area_p5", "crease_max_deg",
        "disagreement_p99", "weight_step_max", "rank_drops_ge_0.05", "mirror_weight_diff_p95")
DENSE_K = 10


HEAT = None    # npz bytes to use instead of the fixture's own heat solve (--heat)


def build(top4, far_fade, hinges=None, asym=0.0, smooth_kw=None):
    """The fixture rig and the dense weights its top-4 started from. smooth_kw: other top4_smooth settings."""
    seen = {}
    t4, t4s = fr.top4, fr.top4_smooth

    def grab(fn, extra=None):
        def w(D, *a, **k):
            seen["D"] = np.array(D, np.float64, copy=True)
            return fn(D, *a, **{**k, **(extra or {})})
        return w

    fr.top4, fr.top4_smooth = grab(t4), grab(t4s, smooth_kw)
    try:
        raw, rep = ss.rig(top4, hinges=hinges, asym=asym, far_fade=far_fade, heat=HEAT)
    finally:
        fr.top4, fr.top4_smooth = t4, t4s
    D = seen["D"]
    J = np.argsort(-D, 1, kind="stable")[:, :DENSE_K]
    W = np.take_along_axis(D, J, 1)
    W = np.where(W >= 1e-4, W, 0)
    W /= np.maximum(W.sum(1, keepdims=True), 1e-12)
    return raw, rep, (J, W)


def measure(raw, rig=None, dense=None):
    r = rig or ea.Rig(raw)
    topo = fa.topology(r)
    rep = fa.audit(raw, rig=r)
    R = fa.regions(r, topo)
    mir = [c for c in r.clips if c.name in MIRRORED]
    out = {"skin": {"inferred_top4": rep["skin"]["rank_boundary"]["inferred_top4"],
                    "weight_step_max": rep["skin"]["weight_steps"]["max"],
                    "share_ge_0.15": rep["skin"]["weight_steps"]["share_ge_0.15"],
                    "rank_drops_ge_0.05": rep["skin"]["rank_boundary"]["drops_with_jump_ge_0.05"]},
           "deform": {k: rep["deform"]["summary"].get(k) for k in ("inverted_triangles_max", "crease_max_deg",
                                                                   "disagreement_p99_max", "strain_p99_max")},
           "regions": rep["regions"], "flags": rep["flags"],
           "pose_mirror_gap": fa.pose_mirror_gap(r, topo, R, mir)}
    if dense is not None:
        clips = [c for c in r.clips if c.name != "TPose"]
        out["posed_vs_dense"] = fa.posed_difference(r, dense[0], dense[1], clips, masks=R["mask"], topo=topo)
    return out, r


def dense_rig(raw, dense):
    r = ea.Rig(raw)
    r.J, r.W = dense[0].astype(np.int64), dense[1]
    return r


def table(res, keys=KEYS, regions=REGIONS):
    cols = list(res)
    lines = ["| region | metric | " + " | ".join(cols) + " |", "|---|---|" + "---|" * len(cols)]
    for g in regions:
        for k in keys:
            vals = []
            for c in cols:
                w = (res[c]["regions"] or {}).get("worst", {}).get(g, {})
                vals.append("-" if w.get(k) is None else str(w.get(k)))
            lines.append(f"| {g} | {k} | " + " | ".join(vals) + " |")
        vals = [str(res[c]["pose_mirror_gap"].get(g, {}).get("max")) for c in cols]
        lines.append(f"| {g} | pose_mirror_gap_max | " + " | ".join(vals) + " |")
        vals = [str(res[c].get("posed_vs_dense", {}).get(g, {}).get("p99", "-")) for c in cols]
        lines.append(f"| {g} | posed_vs_dense_p99 | " + " | ".join(vals) + " |")
    return lines


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    if not a:
        print(__doc__)
        return 2
    global HEAT
    out = Path(a[0])
    out.mkdir(parents=True, exist_ok=True)
    if "--heat" in a:
        HEAT = Path(a[a.index("--heat") + 1]).read_bytes()
    t0 = time.time()
    res, denses = {}, {}
    for key, top4, far, label in VARIANTS:
        raw, rep, dense = build(top4, far)
        (out / f"fixture_{key}.glb").write_bytes(raw)
        m, _ = measure(raw, dense=dense)
        m.update(label=label, top4=top4, far_fade=far, build_report={k: rep.get(k) for k in (
            "top4_mode", "far_fade", "heat_far_influence_vertices", "arm_weight_removed", "heat_smooth")})
        res[key] = m
        denses[far] = (raw, dense)
        print(f"{key}: {time.time() - t0:.0f}s", flush=True)
    for far, (raw, dense) in sorted(denses.items()):
        key = f"dense_far{far:g}"
        m, _ = measure(raw, rig=dense_rig(raw, dense))
        m.update(label=f"untruncated skin (up to {DENSE_K} bones), far fade {far:g}", top4="none", far_fade=far)
        res[key] = m
    # what the far fade alone changes in the untruncated skin's poses
    raw0, d0 = denses[0.0]
    r0 = dense_rig(raw0, d0)
    R0 = fa.regions(r0, fa.topology(r0))
    res["dense_far0"]["posed_far_fade_change"] = fa.posed_difference(
        r0, denses[fr.FAR_FADE][1][0], denses[fr.FAR_FADE][1][1], [c for c in r0.clips if c.name != "TPose"],
        masks=R0["mask"])
    abl = {}
    if "--ablations" in a:
        base = fr.HINGES
        knee, ankle = base[0], base[1]
        trials = {f"elbow_{w}": (knee, ankle, ("upperarm", "lowerarm", "hand", w)) for w in (0.016, 0.024, 0.032,
                                                                                            0.045)}
        trials.update({f"shoulder_blend_{w}": base + (("clavicle", "upperarm", "lowerarm", w),)
                       for w in (0.03, 0.045, 0.06)})
        trials.update({f"wrist_blend_{w}": base + (("lowerarm", "hand", "middle_01", w),) for w in (0.03, 0.05)})
        trials = {k: (h, None) for k, h in trials.items()}
        trials.update({f"radius_{x}": (base, {"radius": x}) for x in (0.02, 0.045, 0.06)})
        trials["kin_bias_0"] = (base, {"kin_bias": 0.0})
        for key, (hinges, kw) in trials.items():
            raw, rep, dense = build("smooth", fr.FAR_FADE, hinges=hinges, smooth_kw=kw)
            m, _ = measure(raw, dense=dense)
            m.update(label=key, hinges=[list(h) for h in hinges], top4_smooth=kw)
            abl[key] = m
            print(f"{key}: {time.time() - t0:.0f}s", flush=True)
    doc = {"tool": "shoulder_fixture_report", "synthetic": True, "fixture": "tests/shoulder_synth.py",
           "fixture_settings": {"grid_m": 0.02, **ss.FIG}, "variants": res, "ablations": abl,
           "heat": "Blender bone heat from " + a[a.index("--heat") + 1] if HEAT is not None else
           "tests/shoulder_synth.py heat_weights (numpy bone heat)",
           "seconds": round(time.time() - t0, 1)}
    (out / "shoulder_fixture_report.json").write_text(json.dumps(doc, indent=1))
    md = ["# Shoulder fixture report (SYNTHETIC)", "", f"Heat: {doc['heat']}.", "", "Worst value over all clips per region "
          "(fluidity_audit regions). Lower is better except thickness_* and area_p5.", ""]
    md += table(res)
    if abl:
        md += ["", "## Ablations (smooth top-4 + far fade, one setting changed)", ""]
        md += table(abl, regions=("shoulder_l", "upperarm_l", "elbow_l", "forearm_l", "back"))
    (out / "shoulder_fixture_report.md").write_text("\n".join(md) + "\n")
    print(f"wrote {out / 'shoulder_fixture_report.json'} in {doc['seconds']} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
