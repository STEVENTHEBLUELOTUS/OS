"""Self-test of an extracted V9.7 kit (run by `edon_kit.py check KIT.zip --selftest`, or by hand after unzipping):

  python3 -I edon_studio/kit_selftest.py

Each kit tool runs as Sigma would run it (its own `python3 -I` process, an empty working folder) on synthetic files
made here from the kit's own fixtures (tests/*_synth.py), and its answer is checked against the known one:
white_tris (1 near-white triangle, on a UV seam), finger_donor (finger weights back on a mitten rig), fluidity_audit
(plain top-4 told from continuous; same curves, skin differs), fluidity_fix (writes a gated repair), garment_studio
(clean trousers pass, a poke fails). Exit 0 when all pass, 3 otherwise.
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


CHECKS = [("white_tris", white_tris), ("finger_donor", finger_donor), ("fluidity_audit", fluidity_audit),
          ("fluidity_fix", fluidity_fix), ("garment_studio", garment_studio)]


def main():
    ok_all = True
    for name, fn in CHECKS:
        if not (HERE / "acceptance" / f"{name}.py").is_file():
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
