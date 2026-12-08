"""Preliminary per-clip salsa tables from recovered clips, using the ORIGINAL teacher-v2 builder's code.

usage: python3 -I salsa_per_clip.py TREE BUILD_RECORD.json GLB CLIPS_RESULTS.json OUT_DIR [clip ...]
TREE contains probes/build_mocap_teacher_v2.py (+ v1) and suite/ (read-only). Nothing is rebuilt or
replaced: per-clip tables go to OUT_DIR/per_clip_tables.npz in the teacher-table format, plus a
comparison of every recomputed per-clip statistic with the original build record.
"""
import importlib.util, json, sys
from pathlib import Path
import numpy as np

tree, record_path, glb, results_path, out = (Path(p) for p in sys.argv[1:6])
want = sys.argv[6:]
sys.path.insert(0, str(tree / "suite")); sys.path.insert(0, str(tree / "probes"))
spec = importlib.util.spec_from_file_location("bmt2", tree / "probes" / "build_mocap_teacher_v2.py")
B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)
record = json.loads(record_path.read_text())
rec_clips = {c["clip"]: c for c in record["clips"]}
results = json.loads(results_path.read_text())
BONES = B.BONES
tdoc, tbin = B.read_glb(B.TEMPLATE)
base = B._base_pose_rotations(tdoc, tbin)
base_q = np.stack([np.asarray(base[b], dtype=np.float64) for b in BONES])
doc, binary = B.read_glb(str(glb))
names = B.node_index(doc)
anims = {a.get("name"): a for a in doc.get("animations", [])}
pelv_i = BONES.index("pelvis")
clips = want or sorted(c for c in anims if c.startswith("Salsa_"))
tables, compare = {}, {}
for cname in clips:
    fs = results[cname]["lift"]["foot_slide_ms"]; m = max(fs["left"], fs["right"])
    tier = "A" if m <= 0.20 else ("B" if m <= 0.50 else "C")
    times, quats, _ = B.clip_bone_quats(doc, binary, anims[cname], names)
    fps = 1.0 / np.median(np.diff(times)); dt = 1.0 / fps
    delta_q = B.quat_mul(B.quat_conj(np.broadcast_to(base_q, quats.shape)), quats)
    raw_pelv_med = float(np.median(2 * np.arccos(np.clip(np.abs(delta_q[:, pelv_i, 3]), 0, 1))))
    delta_q = B.one_euro_quats(delta_q, fps)
    delta_ang = 2 * np.arccos(np.clip(np.abs(delta_q[..., 3]), 0, 1))
    glitch = np.zeros(len(times), dtype=bool)
    for gb in B.GLITCH_BONES:
        glitch |= delta_ang[:, BONES.index(gb)] > B.GLITCH_MAX
    good = (delta_ang[:, pelv_i] <= B.PELVIS_ANGLE_MAX) & (~glitch)
    wpos, _ = B.clip_world_positions(doc, binary, anims[cname], ["pelvis", "ball_l", "ball_r"])
    pelvis_pos, _ = wpos["pelvis"]; ball_l, _ = wpos["ball_l"]; ball_r, _ = wpos["ball_r"]
    corr_pos, delta_xz, _ = B.foot_contact_root_correction(pelvis_pos, ball_l, ball_r, dt)
    sway = B.detrend(corr_pos[:, 0], int(round(2.0 * fps)) | 1)
    sway_f = np.where(good, sway, np.nan); idx = np.arange(len(sway_f)); okm = np.isfinite(sway_f)
    sway_i = np.interp(idx, idx[okm], sway_f[okm]) if okm.sum() > 2 else sway
    peaks = B.find_peaks(sway_i, min_dist=max(3, int(round(0.5 * fps))))
    phase = B.phase_from_peaks(times, peaks)
    usable = good & np.isfinite(phase)
    bone_mask = np.ones(len(BONES), dtype=bool)
    if good.sum() >= 5:
        med = np.median(delta_ang[good], axis=0)
        for fb in ("foot_l", "foot_r"):
            if med[BONES.index(fb)] > 1.6:
                bone_mask[BONES.index(fb)] = False
    cyc = np.diff(times[peaks]) if len(peaks) > 1 else np.array([])
    mine = {"tier": tier, "frames": int(len(times)), "usable_frames": int(usable.sum()), "peaks_found": int(len(peaks)),
            "median_cycle_s": float(np.median(cyc)) if len(cyc) else None,
            "median_pelvis_delta_rad": round(raw_pelv_med, 4), "facing_flipped": bool(raw_pelv_med > 1.0)}
    orig = rec_clips.get(cname, {})
    same = {k: (orig.get(k) == v if not isinstance(v, float) else (orig.get(k) is not None and abs(orig[k] - v) < 1e-9)) for k, v in mine.items()}
    compare[cname] = {"recomputed": mine, "build_record": {k: orig.get(k) for k in mine}, "matches": same,
                      "all_match": all(same.values()), "holdout": cname in B.HOLDOUT,
                      "alignment_shift_bins": record["alignment"].get(cname, {}).get("shift_bins")}
    shift = record["alignment"].get(cname, {}).get("shift_bins")
    if shift is None or mine["facing_flipped"] or usable.sum() < B.MIN_USABLE:
        continue                     # excluded from the original teachers: no table
    ph = (phase + shift / B.N_BINS) % 1.0
    w = np.tile(bone_mask.astype(np.float64)[None, :], (int(usable.sum()), 1))
    excluded = []
    try:
        table, aa_table, ref_q, _, _ = B.build_mean_cycle(ph[usable], delta_q[usable], w, cname)
    except SystemExit as exc:                 # the builder refuses: a masked (convention-flipped) foot
        compare[cname]["table_refused"] = str(exc)
        masked = [BONES[i] for i in range(len(BONES)) if not bone_mask[i]]
        if not masked or any(b not in ("foot_l", "foot_r") for b in masked):
            continue
        # partial table: keep the flipped foot in the mean, but its child joint (ball) must not be scored
        w = np.ones_like(w)
        table, aa_table, ref_q, _, _ = B.build_mean_cycle(ph[usable], delta_q[usable], w, cname)
        excluded = ["ball_" + b[-1] for b in masked]
        compare[cname]["partial_table_excluded_joints"] = excluded
    tables[f"excluded_joints_{cname}"] = np.array(excluded, dtype="U16")
    tables[f"axisangle_table_{cname}"] = np.asarray(aa_table, np.float32)
    tables[f"ref_quats_{cname}"] = np.asarray(ref_q, np.float32)
    tables[f"phase_{cname}"] = ph[usable].astype(np.float32)
    tables[f"delta_q_{cname}"] = delta_q[usable].astype(np.float32)
    tables[f"weights_{cname}"] = bone_mask.astype(np.float32)
out.mkdir(parents=True, exist_ok=True)
np.savez_compressed(out / "per_clip_tables.npz", **tables)
(out / "per_clip_comparison.json").write_text(json.dumps(compare, indent=1))
for c, r in compare.items():
    print(f"{c:26s} holdout={r['holdout']!s:5s} matches_build_record={r['all_match']} table={'refused: ' + r['table_refused'] if 'table_refused' in r else 'built'} {r['recomputed']}")
