"""Rig every static character GLB in a folder with the fitted UAL65 rig (V9.2.11).

python3 -I acceptance/rig_batch.py TEMPLATE.glb STATIC_DIR OUT_DIR QA_TOOLS_DIR [--jobs 2] [--only id1,id2]
    [--markers-dir DIR]   (DIR/<id>.json: person-placed arm markers, see edon_fit_rig.landmarks)
    [--top4 auto|continuous|plain]   (auto, the default: build both, keep the one with more screen passes;
                                      a tie keeps continuous; both screens are recorded)

Per character: fitted skeleton + template-transfer weights (edon_fit_rig.py), bone-heat weights on a
voxel proxy (blender_heat_weights.py), final build with the heat weights, Khronos validation
(tools/node/validate.mjs) and the V9.2 deformation screen (screen_multipart.py). Results go to
OUT_DIR/summary.json; one failure does not stop the batch. Geometry is never decimated.
"""
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
EDON = os.path.dirname(HERE)


def run(cmd, timeout):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=EDON)
    return r.returncode, r.stdout, r.stderr


def choose_top4(screens):
    """The top-4 variant whose screen passed more clips; a tie (or two failed screens) keeps "continuous"."""
    def passes(m):
        c = screens.get(m)
        return c.get("SCREEN_PASS", -1) if isinstance(c, dict) else -1
    return "plain" if passes("plain") > passes("continuous") else "continuous"


def one(tpl, static, out_dir, qa, markers_dir=None, top4="auto"):
    cid = os.path.splitext(os.path.basename(static))[0]
    row = {"id": cid, "static": static}
    mk = os.path.join(markers_dir, f"{cid}.json") if markers_dir else None
    mk_args = ["--markers", mk] if mk and os.path.exists(mk) else []
    allow = []
    if mk_args:
        row["markers"] = mk
        allow = json.load(open(mk)).get("heat_allow_missing", [])
    heat_extra = ["--allow-missing", ",".join(allow)] if allow else []
    fit_extra = ["--heat-allow-missing", ",".join(allow)] if allow else []
    t0 = time.time()
    pre, npz = f"{out_dir}/{cid}_pre.glb", f"{out_dir}/{cid}_heat.npz"
    final, rep = f"{out_dir}/{cid}_UAL65.glb", f"{out_dir}/{cid}_UAL65.json"
    try:
        if os.path.exists(npz):   # the skeleton is deterministic, so an earlier heat solve is reused
            heat, row["heat"] = npz, ["reused " + os.path.basename(npz)]
        else:
            code, so, se = run([sys.executable, "-I", "edon_fit_rig.py", tpl, static, pre, "--name", f"C_{cid}",
                                "--smooth", "0"] + mk_args, 1800)   # only its skeleton is used (by bone heat)
            if code:
                row["error"] = "fit: " + (se.strip().splitlines() or ["?"])[-1]
                return row
            code, so, se = run(["blender", "-b", "--factory-startup", "--python", f"{HERE}/blender_heat_weights.py",
                                "--", pre, npz] + heat_extra, 3600)
            heat = npz if code == 0 and os.path.exists(npz) else None
            row["heat"] = [ln for ln in so.splitlines() if ln.startswith("HEAT")]
        lock = json.load(open(mk)).get("pocket_lock") if mk_args else None
        modes = ["continuous", "plain"] if top4 == "auto" else [top4]
        screens, built = {}, {}
        for m in modes:
            f_glb, f_rep, f_sj = (f"{out_dir}/{cid}_{m}{ext}" for ext in ("_UAL65.glb", "_UAL65.json", "_screen.json"))
            args = [sys.executable, "-I", "edon_fit_rig.py", tpl, static, f_glb, "--name", f"C_{cid}", "--report", f_rep,
                    "--top4", m] + (["--png", f"{out_dir}/{cid}_skel.png"] if m == modes[0] else []) + \
                (["--heat", heat] if heat else []) + mk_args + fit_extra
            code, so, se = run(args, 3600)
            if code:
                row["error"] = f"final ({m}): " + (se.strip().splitlines() or ["?"])[-1]
                return row
            if lock:   # hands modelled inside pockets: keep them there in every clip (acceptance/pocket_lock.py)
                code, so, se = run([sys.executable, "-I", f"{HERE}/pocket_lock.py", f_glb, f_glb + ".tmp",
                                    "--sides", ",".join(lock)], 1800)
                if code:
                    row["error"] = "pocket_lock: " + (se.strip().splitlines() or ["?"])[-1]
                    return row
                os.replace(f_glb + ".tmp", f_glb)
                row["pocket_lock"] = lock
            code, so, se = run(["node", "tools/node/validate.mjs", f_glb], 1200)
            khr = so.strip().splitlines()[-1] if so.strip() else se.strip()[-200:]
            code, so, se = run([sys.executable, "-I", f"{HERE}/screen_multipart.py", qa, f_glb, f_sj, "--samples", "17",
                                "--reference-joint", "pelvis"], 5400)
            screens[m] = json.load(open(f_sj))["counts"] if os.path.exists(f_sj) else (se.strip()[-300:] or "screen failed")
            built[m] = (f_glb, f_rep, f_sj, khr)
        pick = choose_top4(screens)
        f_glb, f_rep, f_sj, khr = built[pick]
        os.replace(f_glb, final)
        os.replace(f_rep, rep)
        os.replace(f_sj, f"{out_dir}/{cid}_screen.json")
        for m, (g, r_, sj_, _) in built.items():   # the variant not kept: its screen stays on record, its GLB goes
            if m != pick:
                for path in (g, r_):
                    if os.path.exists(path):
                        os.remove(path)
        r = json.load(open(rep))
        row.update({k: r[k] for k in ("vertices", "triangles", "clips", "flags", "weight_source",
                                       "heat_unweighted_vertices", "heat_smooth_iterations")})
        row["khronos"] = khr.replace(f"{cid}_{pick}_UAL65.glb", f"{cid}_UAL65.glb")
        row["screen"] = screens[pick]
        row["top4"] = pick
        row["top4_screens"] = screens
        if os.path.exists(pre):
            os.remove(pre)
    except subprocess.TimeoutExpired as e:
        row["error"] = f"timeout: {e.cmd[:3]}"
    row["seconds"] = round(time.time() - t0, 1)
    return row


def main(argv):
    tpl, static_dir, out_dir, qa = argv[:4]
    opts = argv[4:]
    jobs = int(opts[opts.index("--jobs") + 1]) if "--jobs" in opts else 2
    only = set(opts[opts.index("--only") + 1].split(",")) if "--only" in opts else None
    markers_dir = opts[opts.index("--markers-dir") + 1] if "--markers-dir" in opts else None
    top4 = opts[opts.index("--top4") + 1] if "--top4" in opts else "auto"
    if top4 not in ("auto", "continuous", "plain"):
        raise SystemExit("--top4 must be auto, continuous or plain")
    os.makedirs(out_dir, exist_ok=True)
    files = sorted(os.path.join(static_dir, f) for f in os.listdir(static_dir) if f.endswith(".glb"))
    if only:
        files = [f for f in files if os.path.splitext(os.path.basename(f))[0] in only]
    path = f"{out_dir}/summary.json"
    rows = json.load(open(path)) if os.path.exists(path) else {}
    with ThreadPoolExecutor(jobs) as ex:
        for row in ex.map(lambda f: one(tpl, f, out_dir, qa, markers_dir, top4), files):
            rows[row["id"]] = row
            json.dump(rows, open(path, "w"), indent=1)
            print(row["id"], row.get("error") or f"{row.get('khronos')} | screen {row.get('screen')} | "
                  f"top4 {row.get('top4')} {row.get('top4_screens')} | {row.get('weight_source')} | {row.get('seconds')} s",
                  flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
