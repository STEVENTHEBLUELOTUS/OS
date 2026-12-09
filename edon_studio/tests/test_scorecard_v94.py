"""Render scorecard (Sigma's graphics design, step 8): measured header + standard tiles for Steven's grade."""
import json
import shutil
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "acceptance"))
sys.path.insert(0, str(ROOT / "tests"))
import fitrig_synth as fs  # noqa: E402
import scorecard as sc  # noqa: E402


def test_header_counts_come_from_the_file(tmp_path):
    p = tmp_path / "t.glb"
    p.write_bytes(fs.template_glb())
    m = sc.measure(p)
    assert m["joints"] == len(fs.NAMES) and m["clips"] == 2 and m["triangles"] > 0 and len(m["sha256"]) == 64


def test_compose_lays_out_every_tile_with_its_label(tmp_path):
    tiles = []
    for i, name in enumerate(("bind_front", "face", "Walk_Loop")):
        Image.new("RGB", (50, 50), (i * 60, 100, 100)).save(tmp_path / f"{name}.png")
        tiles.append({"file": f"{name}.png", "label": name})
    out = tmp_path / "card.jpg"
    w, h = sc.compose(tmp_path, {"tiles": tiles, "missing_clips": []}, "header", out, 64)
    assert (w, h) == (3 * 64, 64 + 48) and out.exists()


@pytest.mark.skipif(shutil.which("blender") is None, reason="Blender not installed")
def test_scorecard_renders_bind_face_and_clip_tiles(tmp_path):
    p = tmp_path / "t.glb"
    p.write_bytes(fs.template_glb())
    out = tmp_path / "card.jpg"
    assert sc.main([str(p), str(out), "--size", "64", "--clips", "Wave,NotThere"]) == 0
    w, h = Image.open(out).size
    assert w == 5 * 64                                  # front, quarter, side, face, Wave
