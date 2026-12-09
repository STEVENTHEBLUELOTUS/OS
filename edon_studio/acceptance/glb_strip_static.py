"""Recover the static model from a rigged GLB (V9.3).

python3 -I acceptance/glb_strip_static.py RIGGED.glb STATIC.glb

Drops the skin, JOINTS_0/WEIGHTS_0, joint nodes and animations, keeps the single mesh node (it must have an
identity transform), its material, textures and every vertex and triangle, then removes accessors and buffer
views nothing uses. Used to rig a character again from another studio's rigged file when the original
static source is not at hand (for example the two Meshy_TRES characters in Codex's V9.3 packs).
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pocket_lock as pl  # noqa: E402
from edon_gltf_fix import read_glb, write_glb  # noqa: E402

IDENTITY = {"translation": [0, 0, 0], "rotation": [0, 0, 0, 1], "scale": [1, 1, 1],
            "matrix": [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]}


def strip(data: bytes) -> bytes:
    g, blob = read_glb(data)
    mesh_nodes = [i for i, n in enumerate(g["nodes"]) if "mesh" in n]
    if len(mesh_nodes) != 1:
        raise ValueError(f"expected one mesh node, found {len(mesh_nodes)}")
    mn = g["nodes"][mesh_nodes[0]]
    for key, ident in IDENTITY.items():
        if key in mn and [float(x) for x in mn[key]] != [float(x) for x in ident]:
            raise ValueError(f"mesh node has a non-identity {key}")
    for p in g["meshes"][mn["mesh"]]["primitives"]:
        p["attributes"].pop("JOINTS_0", None)
        p["attributes"].pop("WEIGHTS_0", None)
    g["nodes"] = [{"name": mn.get("name", "Character"), "mesh": mn["mesh"]}]
    g["scenes"] = [{"nodes": [0]}]
    g["scene"] = 0
    g.pop("skins", None)
    g.pop("animations", None)
    g.pop("extras", None)
    pl.prune_unused(g)
    return write_glb(g, blob)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(2)
    Path(sys.argv[2]).write_bytes(strip(Path(sys.argv[1]).read_bytes()))
