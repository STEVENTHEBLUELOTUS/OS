"""Self-test of an extracted V9.7 kit (run by `edon_kit.py check KIT.zip --selftest`, or by hand after unzipping):

  python3 -I edon_studio/kit_selftest.py

Each kit tool runs as Sigma would run it (its own `python3 -I` process, an empty working folder) on synthetic files
made here from the kit's own fixtures (tests/*_synth.py), and its answer is checked against the known one:
white_tris (1 near-white triangle, on a UV seam), finger_donor (finger weights back on a mitten rig), fluidity_audit
(plain top-4 told from continuous; same curves, skin differs), fluidity_fix (writes a gated repair), garment_studio
(clean trousers pass, a poke fails), and from V9.8 shoulders (Sofia's back/arms/shoulders: on the shoulder fixture,
edon_fit_rig.py's V9.3 build --top4 plain --far-fade 0 folds the back in a spine twist and its default build folds
nothing there, as fluidity_audit's regions measure), and from V9.9 gutter (the texture cap on the gutter fixture:
edon_textures.py --gutter off leaves near-white triangles along the island borders, its default --gutter auto
leaves none, as white_tris counts) and texture_swap (the big3 runbook on the fixture: the capped build has near-white
triangles, the master's texture put back on it by texture_swap.py has none, and its re-cap with gutter dilation has
none), and from V9.10 rebake (the leg fixture: texture_fidelity.py finds the decimated build's hem band at the
wrong heights, at least 10% of its surface off by more than 0.25; texture_rebake.py writes the source's colours on
its own UVs, and the same measure then finds at most 2%). A check whose files are not in the kit is skipped.
Exit 0 when all pass, 3 otherwise.
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tests"))


def _run(tool, *args, cwd):
    return subprocess.run([sys.executable, "-I", str(HERE / "acceptance" / tool), *map(str, args)], cwd=cwd,
                          capture_output=True, text=True, timeout=900)


def white_tris(d):
    import tex_synth as ts
    (d / "t.glb").write_bytes(ts.textured_glb(ts.png_red_island()))
    r = _run("white_tris.py", d / "t.glb", "--json", d / "t.json", cwd=d)
    rep = json.loads((d / "t.json").read_text()) if r.returncode == 0 else {}
    return r.returncode == 0 and rep.get("white_triangles") == 1 and rep.get("white_on_seams") == 1, r


def finger_donor(d):
    from finger_synth import rig
    donor, _ = rig(True)
    target, _ = rig(False, cuff=True)
    (d / "donor.glb").write_bytes(donor)
    (d / "target.glb").write_bytes(target)
    r = _run("finger_donor.py", d / "donor.glb", d / "target.glb", d / "out.glb", d / "rep.json", cwd=d)
    rep = json.loads((d / "rep.json").read_text()) if (d / "rep.json").exists() else {}
    return r.returncode == 0 and (d / "out.glb").exists() and all(rep.get("gates", {"x": False}).values()), r


def fluidity_audit(d):
    import anim_synth as an
    (d / "plain.glb").write_bytes(an.chain_glb(sigma_bones=1.5, top4="plain"))
    (d / "cont.glb").write_bytes(an.chain_glb(sigma_bones=1.5))
    r = _run("fluidity_audit.py", "compare", d / "plain.glb", d / "cont.glb", "--names", "Sofia,Elder", "--json",
             d / "c.json", cwd=d)
    rep = json.loads((d / "c.json").read_text()) if r.returncode == 0 else {}
    v = " | ".join(rep.get("verdict", []))
    return r.returncode == 0 and "skin and the mesh" in v and "Sofia plain-like" in v, r


def fluidity_fix(d):
    import anim_synth as an
    (d / "plain.glb").write_bytes(an.chain_glb(sigma_bones=1.5, top4="plain"))
    r = _run("fluidity_fix.py", d / "plain.glb", d / "fixed.glb", "--json", d / "f.json", cwd=d)
    return r.returncode == 0 and (d / "fixed.glb").exists(), r


def garment_studio(d):
    import garment_synth as gs
    leg = gs.leg_rig(49)
    (d / "leg.glb").write_bytes(leg)
    (d / "pants.glb").write_bytes(gs.sleeve(leg))
    (d / "poke.glb").write_bytes(gs.sleeve(leg, poke=0.01))
    r = _run("garment_studio.py", "fit", d / "leg.glb", d / "pants.glb", d / "out.glb", "--cull", cwd=d)
    r2 = _run("garment_studio.py", "fit", d / "leg.glb", d / "poke.glb", d / "bad.glb", cwd=d)
    return r.returncode == 0 and r2.returncode == 3 and not (d / "bad.glb").exists(), r


def shoulders(d):
    import shoulder_synth as ss
    glb, tpl, heat = ss.prepared()
    for f, b in (("s.glb", glb), ("t.glb", tpl), ("h.npz", heat)):
        (d / f).write_bytes(b)
    folds = {}
    for name, extra in (("v93", ["--top4", "plain", "--far-fade", "0"]), ("v98", [])):
        r = subprocess.run([sys.executable, "-I", str(HERE / "edon_fit_rig.py"), *map(str, (
            d / "t.glb", d / "s.glb", d / f"{name}.glb", "--heat", d / "h.npz", *extra))], cwd=d,
            capture_output=True, text=True, timeout=900)
        if r.returncode:
            return False, r
        twist = ss.add_clips((d / f"{name}.glb").read_bytes(), clips={"SpineTwist": ss.CLIPS["SpineTwist"]})
        (d / f"{name}_twist.glb").write_bytes(twist)
        r = _run("fluidity_audit.py", "audit", d / f"{name}_twist.glb", "--clips", "SpineTwist", "--json",
                 d / f"{name}.json", cwd=d)
        if r.returncode:
            return False, r
        folds[name] = json.loads((d / f"{name}.json").read_text())["regions"]["worst"]["back"]["inverted"]
    r.stdout += f"\nback folds in a spine twist: V9.3 build {folds['v93']}, V9.8 build {folds['v98']}"
    return folds["v93"] >= 10 and folds["v98"] == 0, r


def gutter(d):
    import gutter_synth as gs
    (d / "in.glb").write_bytes(gs.glb())
    white = {}
    for name, extra in (("off", ["--gutter", "off"]), ("auto", [])):
        r = subprocess.run([sys.executable, "-I", str(HERE / "edon_textures.py"), *map(str, (
            d / "in.glb", d / f"{name}.glb", "--max-texture", gs.CAP, *extra))], cwd=d,
            capture_output=True, text=True, timeout=900)
        if r.returncode:
            return False, r
        r = _run("white_tris.py", d / f"{name}.glb", "--json", d / f"{name}.json", cwd=d)
        if r.returncode:
            return False, r
        white[name] = json.loads((d / f"{name}.json").read_text())["white_triangles"]
    r.stdout += f"\nnear-white triangles after the cap: --gutter off {white['off']}, default (auto) {white['auto']}"
    return white["off"] >= 150 and white["auto"] == 0, r


def texture_swap(d):
    import gutter_synth as gs
    (d / "master.glb").write_bytes(gs.glb())
    cap = ["--max-texture", gs.CAP]
    for tool, *args in (("edon_textures.py", d / "master.glb", d / "build.glb", *cap, "--gutter", "off"),
                        ("acceptance/texture_swap.py", d / "master.glb", d / "build.glb", d / "swapped.glb"),
                        ("edon_textures.py", d / "swapped.glb", d / "dilated.glb", *cap)):
        r = subprocess.run([sys.executable, "-I", str(HERE / tool), *map(str, args)], cwd=d,
                           capture_output=True, text=True, timeout=900)
        if r.returncode:
            return False, r
    white = {}
    for name in ("build", "swapped", "dilated"):
        r = _run("white_tris.py", d / f"{name}.glb", "--json", d / f"{name}.json", cwd=d)
        if r.returncode:
            return False, r
        white[name] = json.loads((d / f"{name}.json").read_text())["white_triangles"]
    r.stdout += (f"\nnear-white triangles: capped build {white['build']}, master texture on it {white['swapped']}, "
                 f"re-capped with gutter dilation {white['dilated']}")
    return white["build"] >= 150 and white["swapped"] == 0 and white["dilated"] == 0, r


def rebake(d):
    import rebake_synth as rs
    (d / "source.glb").write_bytes(rs.source())
    (d / "build.glb").write_bytes(rs.target())
    r = _run("texture_fidelity.py", d / "source.glb", d / "build.glb", "--json", d / "before.json", cwd=d)
    if r.returncode:
        return False, r
    r = _run("texture_rebake.py", d / "source.glb", d / "build.glb", d / "rebaked.glb", "--no-fidelity", cwd=d)
    if r.returncode:
        return False, r
    r = _run("texture_fidelity.py", d / "source.glb", d / "rebaked.glb", "--json", d / "after.json", cwd=d)
    if r.returncode:
        return False, r
    off = {n: json.loads((d / f"{n}.json").read_text())["off_share_0.25"] for n in ("before", "after")}
    r.stdout += f"\nsurface off by more than 0.25: decimated build {off['before']:.2%}, re-baked {off['after']:.2%}"
    return off["before"] >= 0.10 and off["after"] <= 0.02, r


CHECKS = [("white_tris", white_tris, ["acceptance/white_tris.py"]),
          ("finger_donor", finger_donor, ["acceptance/finger_donor.py"]),
          ("fluidity_audit", fluidity_audit, ["acceptance/fluidity_audit.py"]),
          ("fluidity_fix", fluidity_fix, ["acceptance/fluidity_fix.py"]),
          ("garment_studio", garment_studio, ["acceptance/garment_studio.py"]),
          ("shoulders", shoulders, ["edon_fit_rig.py", "acceptance/fluidity_audit.py", "tests/shoulder_synth.py"]),
          ("gutter", gutter, ["edon_textures.py", "acceptance/white_tris.py", "tests/gutter_synth.py"]),
          ("texture_swap", texture_swap, ["acceptance/texture_swap.py", "edon_textures.py", "acceptance/white_tris.py",
                                          "tests/gutter_synth.py"]),
          ("rebake", rebake, ["acceptance/texture_rebake.py", "acceptance/texture_fidelity.py", "edon_rebake.py",
                              "tests/rebake_synth.py"])]


def main():
    ok_all = True
    for name, fn, needs in CHECKS:
        if not all((HERE / n).is_file() for n in needs):
            print(f"SKIP {name}: not in this kit")
            continue
        with tempfile.TemporaryDirectory() as t:
            try:
                ok, r = fn(Path(t))
                detail = (r.stdout.strip().splitlines() or [""])[-1][:160]
                err = (r.stderr.strip().splitlines() or [""])[-1][:160]
            except Exception as e:                       # a fixture failed to build: report, do not hide
                ok, detail, err = False, "", f"{type(e).__name__}: {e}"
        ok_all &= ok
        print(f"{'PASS' if ok else 'FAIL'} {name}: {detail}" + ("" if ok else f" | {err}"))
    print("SELFTEST " + ("PASS" if ok_all else "FAIL"))
    return 0 if ok_all else 3


if __name__ == "__main__":
    sys.exit(main())
