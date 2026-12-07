"""Edon 3-D Labs & Studio — packager, discovery and 3-D HUD (v9.1, stdlib only, Pydroid-safe).

What changed from the v9.0 handoff script (each item was reproduced against real files):
  * No invented model data. v9.0 shipped a CHARACTER_CATALOG of typed-in vertex, joint and
    animation counts. Measured on the real archives, all 12 Orion FBX characters have 0 bones
    and 0 animations (234,904-1,272,992 triangles), and both Meshy_UN GLBs have ~540k vertices
    with no skin. Discovery now measures what it can and reports None for what it cannot.
  * Meshy bundles: a Meshy ".fbx"/".obj" export is a ZIP holding the real model + textures.
    v9.0 listed the outer ZIP as an FBX and streamed it to FBXLoader, which fails. Discovery
    now unwraps the bundle and points at the real model inside.
  * 3MF conversion uses edon_mesh_convert (correct GLB buffer views, real errors instead of a
    placeholder box, units and Z-up handled, FBX with Geometry + Connections).
  * HUD importmap and server URL contained Markdown link syntax ("[https://...](https://...)"),
    which breaks module loading and the printed URL. Fixed.
  * Originals are no longer copied into the output zip by default (they are 70-105 MB each).
    Use --include-originals to embed them; duplicate names still get _dupN suffixes.
  * Rig, animation and cutscene outputs are labelled plan_only: they are specifications,
    not rigged or animated assets.
"""
from __future__ import annotations

import argparse
import http.server
import io
import json
import os
import re
import socketserver
import struct
import threading
import urllib.parse
import webbrowser
import zipfile
from datetime import datetime

import edon_mesh_convert as conv

VERSION = "9.1.1"
SUPPORTED_3D_EXTS = (".glb", ".gltf", ".fbx", ".obj", ".3mf")
OUTPUT_PREFIX = "Edon_3D_Labs_Studio_Pack_"
WORKSPACE_NAME = "Edon_3D_Labs_Studio_Workspace"
STUDIO_TRI_CEILING = 20_000_000

DEFAULT_SEARCH_DIRS = [
    ".",
    "/storage/emulated/0/Download", "/sdcard/Download",
    "/storage/emulated/0/Documents", "/sdcard/Documents",
    "/storage/emulated/0/Meshy",
    os.path.expanduser("~/Downloads"), os.path.expanduser("~/Documents"),
]

UAL65_BONES = [
    "root", "pelvis", "spine_01", "spine_02", "spine_03", "neck_01", "neck_02", "head", "jaw", "eye_l", "eye_r",
    "clavicle_l", "upperarm_l", "lowerarm_l", "hand_l", "thumb_01_l", "thumb_02_l", "thumb_03_l",
    "index_01_l", "index_02_l", "index_03_l", "middle_01_l", "middle_02_l", "middle_03_l",
    "ring_01_l", "ring_02_l", "ring_03_l", "pinky_01_l", "pinky_02_l", "pinky_03_l",
    "clavicle_r", "upperarm_r", "lowerarm_r", "hand_r", "thumb_01_r", "thumb_02_r", "thumb_03_r",
    "index_01_r", "index_02_r", "index_03_r", "middle_01_r", "middle_02_r", "middle_03_r",
    "ring_01_r", "ring_02_r", "ring_03_r", "pinky_01_r", "pinky_02_r", "pinky_03_r",
    "thigh_l", "calf_l", "foot_l", "ball_l", "thigh_r", "calf_r", "foot_r", "ball_r",
    "twist_upperarm_l", "twist_lowerarm_l", "twist_upperarm_r", "twist_lowerarm_r",
    "twist_thigh_l", "twist_calf_l", "twist_thigh_r", "twist_calf_r",
]
assert len(UAL65_BONES) == 65 and len(set(UAL65_BONES)) == 65


# ============================================================================ probes
def sniff_format(name: str, head: bytes) -> str:
    """Format from content first, extension second. 'BUNDLE' = a ZIP posing as a model file."""
    low = name.lower()
    if head[:4] == b"glTF":
        return "GLB"
    if head[:18] == b"Kaydara FBX Binary":
        return "FBX"
    if head[:4] == b"PK\x03\x04":
        return "3MF" if low.endswith(".3mf") else "BUNDLE"
    ext = os.path.splitext(low)[1].lstrip(".").upper()
    return ext or "UNKNOWN"


def probe_glb(raw_head: bytes) -> dict:
    """Read counts from a GLB's JSON chunk. raw_head must contain the 20-byte header + JSON."""
    clen = struct.unpack_from("<I", raw_head, 12)[0]
    j = json.loads(raw_head[20:20 + clen])
    acc = j.get("accessors", [])
    verts = tris = 0
    for m in j.get("meshes", []):
        for p in m.get("primitives", []):
            pos = p.get("attributes", {}).get("POSITION")
            if pos is not None:
                verts += acc[pos]["count"]
            if "indices" in p:
                tris += acc[p["indices"]]["count"] // 3
            elif pos is not None:
                tris += acc[pos]["count"] // 3
    skins = j.get("skins", [])
    return {"vertices": verts, "triangles": tris,
            "joints": max((len(s.get("joints", [])) for s in skins), default=0),
            "animations": len(j.get("animations", [])), "measured": True}


def _read_glb_head(fh) -> bytes:
    head = fh.read(20)
    if len(head) < 20:
        return head
    clen = struct.unpack_from("<I", head, 12)[0]
    return head + fh.read(clen)


UNMEASURED = {"vertices": None, "triangles": None, "joints": None, "animations": None, "measured": False}


# ============================================================================ discovery
def _asset(**kw) -> dict:
    base = {"label": "", "archive": "", "inner_path": "", "nested_path": "", "source_type": "",
            "disk_path": "", "format": "", "on_device": True}
    base.update(UNMEASURED)
    base.update(kw)
    return base


def _scan_zip(full_path: str, assets: list) -> None:
    fname = os.path.basename(full_path)
    with zipfile.ZipFile(full_path) as zf:
        for info in zf.infolist():
            if info.is_dir() or not info.filename.lower().endswith(SUPPORTED_3D_EXTS):
                continue
            with zf.open(info) as fh:
                head = fh.read(32)
            fmt = sniff_format(info.filename, head)
            if fmt == "BUNDLE":
                # Meshy-style bundle: open it and expose the real model inside
                with zf.open(info) as fh:
                    inner_zip = zipfile.ZipFile(io.BytesIO(fh.read()))
                for inner in inner_zip.infolist():
                    if inner.is_dir() or not inner.filename.lower().endswith(SUPPORTED_3D_EXTS):
                        continue
                    with inner_zip.open(inner) as ih:
                        ihead = _read_glb_head(ih) if inner.filename.lower().endswith(".glb") else ih.read(32)
                    ifmt = sniff_format(inner.filename, ihead)
                    a = _asset(label=f"{os.path.splitext(fname)[0]} -> {os.path.basename(inner.filename)}",
                               archive=fname, inner_path=info.filename, nested_path=inner.filename,
                               source_type="zip_nested", disk_path=full_path, format=ifmt,
                               bytes=inner.file_size)
                    if ifmt == "GLB":
                        a.update(probe_glb(ihead))
                    assets.append(a)
                continue
            a = _asset(label=f"{os.path.splitext(fname)[0]} -> {os.path.basename(info.filename)}",
                       archive=fname, inner_path=info.filename, source_type="zip",
                       disk_path=full_path, format=fmt, bytes=info.file_size)
            if fmt == "GLB":
                with zf.open(info) as fh:
                    a.update(probe_glb(_read_glb_head(fh)))
            assets.append(a)


def discover_models(search_dirs=None):
    """Walk the folders; open every .zip (including Meshy bundles inside it) and every model file.

    Returns (assets, zip_count, errors). Counts are measured from file bytes (GLB) or left None."""
    search_dirs = DEFAULT_SEARCH_DIRS if search_dirs is None else search_dirs
    assets, errors, seen, visited = [], [], set(), set()
    zip_count = 0
    for folder in search_dirs:
        if not os.path.isdir(folder):
            continue
        real = os.path.realpath(folder)
        if real in visited:
            continue
        visited.add(real)
        for root, dirs, files in os.walk(real):
            dirs[:] = [d for d in dirs if d != WORKSPACE_NAME and not d.startswith(".")]
            for fname in sorted(files):
                full = os.path.realpath(os.path.join(root, fname))
                if full in seen:
                    continue
                seen.add(full)
                low = fname.lower()
                try:
                    if low.endswith(".zip") and not fname.startswith(OUTPUT_PREFIX):
                        zip_count += 1
                        _scan_zip(full, assets)
                    elif low.endswith(SUPPORTED_3D_EXTS):
                        with open(full, "rb") as fh:
                            head = _read_glb_head(fh) if low.endswith(".glb") else fh.read(32)
                        fmt = sniff_format(fname, head)
                        a = _asset(label=os.path.splitext(fname)[0], archive="(standalone file)",
                                   inner_path=fname, source_type="file", disk_path=full, format=fmt,
                                   bytes=os.path.getsize(full))
                        if fmt == "GLB":
                            a.update(probe_glb(head))
                        assets.append(a)
                except (zipfile.BadZipFile, OSError, ValueError, KeyError, struct.error) as exc:
                    errors.append({"path": full, "error": f"{type(exc).__name__}: {exc}"})
    for i, a in enumerate(assets):
        a["id"] = i
    return assets, zip_count, errors


def read_asset_bytes(asset: dict) -> bytes:
    st = asset["source_type"]
    if st == "file":
        with open(asset["disk_path"], "rb") as fh:
            return fh.read()
    with zipfile.ZipFile(asset["disk_path"]) as zf:
        data = zf.read(asset["inner_path"])
    if st == "zip_nested":
        with zipfile.ZipFile(io.BytesIO(data)) as inner:
            data = inner.read(asset["nested_path"])
    return data


# ============================================================================ plans (labelled)
def rig_plan(asset: dict) -> dict:
    return {"asset": asset["label"], "status": "plan_only",
            "note": "Specification for a UAL65 rig. The source mesh is not rigged by this tool.",
            "source_joints_measured": asset.get("joints"), "target_bones": len(UAL65_BONES),
            "bones": list(UAL65_BONES)}


def animation_plan(asset: dict, fps: int = 30) -> dict:
    names = ["Idle_Breathing", "Walk_Swagger", "Sprint_Full", "IpMan_ChainPunch_01", "Barrio_Salsa_Basic",
             "Cut_TacticalBrief"]
    return {"asset": asset["label"], "status": "plan_only", "fps": fps,
            "source_animations_measured": asset.get("animations"),
            "planned_clips": names, "note": "Clip names only; no keyframes are produced here."}


def cutscene_plan(assets: list, name: str = "Edon_Opening_Cutscene") -> dict:
    """Two-shot cutscene timeline using the first discovered models as cast (plan only)."""
    cast = [a["label"] for a in assets[:3]] or ["(no models found)"]
    lead, second, third = (cast + cast[-1:] * 2)[:3]
    return {"cutscene_name": name, "status": "plan_only", "fps": 30,
            "note": "Camera and cast timeline. Actors are static meshes until rigged and animated.",
            "shots": [
                {"shot": 1, "duration_sec": 4.0,
                 "camera": {"type": "orbit_dolly", "from": [2.2, 1.5, 2.8], "to": [0.0, 1.0, 0.0]},
                 "actors": [{"actor": lead, "anim": "Idle_Breathing", "pos": [0.0, 0.0, 0.0]}]},
                {"shot": 2, "duration_sec": 5.0,
                 "camera": {"type": "tracking_medium", "from": [1.4, 1.25, 1.9], "to": [0.0, 1.1, 0.0]},
                 "actors": [{"actor": lead, "anim": "IpMan_ChainPunch_01", "pos": [-0.5, 0.0, 0.0]},
                            {"actor": second, "anim": "Cut_TacticalBrief", "pos": [0.7, 0.0, 0.2]},
                            {"actor": third, "anim": "Barrio_Salsa_Basic", "pos": [1.8, 0.0, -0.3]}]},
            ]}


def scene_layout(assets: list) -> dict:
    return {"scene_id": "Edon_Barrio_Master_Stage_01", "status": "layout_only",
            "renderer_targets": ["Godot_4.4.1_Compatibility", "Godot_4.7.2", "ThreeJS_HUD"],
            "placements": [{"slot": i, "label": a["label"], "format": a["format"],
                            "position": [(i % 5 - 2) * 1.8, 0.0, -(i // 5) * 2.2]}
                           for i, a in enumerate(assets)]}


def budget_summary(assets: list, converted: list) -> dict:
    # 3MF counts come from `converted` (one entry per conversion), so skip them here
    measured = [a["triangles"] for a in assets if a.get("triangles") is not None and a["format"] != "3MF"]
    measured += [c["triangles"] for c in converted if "triangles" in c]
    unmeasured = sum(1 for a in assets if a.get("triangles") is None and a["format"] != "3MF")
    total = sum(measured)
    return {"ceiling": STUDIO_TRI_CEILING, "measured_total": total, "headroom": STUDIO_TRI_CEILING - total,
            "over_ceiling": total > STUDIO_TRI_CEILING, "unmeasured_assets": unmeasured,
            "certified": unmeasured == 0 and total <= STUDIO_TRI_CEILING}


# ============================================================================ HUD
HUD_TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no"/>
<title>Edon 3-D Labs &amp; Studio HUD v__VERSION__</title>
<style>
:root{--bg:#090d16;--panel:rgba(15,23,42,.9);--b:rgba(56,189,248,.3);--a:#38bdf8;--ok:#34d399;--w:#fbbf24;--t:#f1f5f9;--m:#94a3b8}
*{box-sizing:border-box;margin:0;padding:0;font-family:system-ui,sans-serif}
body{background:var(--bg);color:var(--t);overflow:hidden;height:100vh}
#c{position:fixed;inset:0}
.p{position:fixed;z-index:9;background:var(--panel);border:1px solid var(--b);border-radius:14px;padding:10px 12px}
#top{top:10px;left:10px;right:10px;display:flex;justify-content:space-between;gap:8px}
#top h1{font-size:14px;color:var(--a)} #top span{font-size:11px;color:var(--m)}
#info{top:66px;left:10px;width:min(320px,calc(100vw - 20px));font-size:12px}
#info b{display:block;font-size:13px;word-break:break-word;margin-bottom:4px}
.g{display:grid;grid-template-columns:1fr 1fr;gap:5px;margin:6px 0}
.g div{background:rgba(255,255,255,.04);padding:5px 7px;border-radius:8px}
.g label{display:block;font-size:10px;color:var(--m);text-transform:uppercase}
#st{font-size:11px} .ok{color:var(--ok)} .warn{color:var(--w)}
#bot{bottom:10px;left:10px;right:10px;display:flex;flex-wrap:wrap;gap:6px}
select,button,label.f{background:#1e293b;color:#fff;border:1px solid var(--b);border-radius:10px;padding:8px 11px;font-size:13px}
select{flex:1;min-width:180px} button.on{background:var(--a);color:#090d16}
input[type=file]{display:none}
</style></head><body>
<div id="c"></div>
<div id="top" class="p"><div><h1>EDON 3-D LABS &amp; STUDIO v__VERSION__</h1>
<span>__ZIPS__ zip archives &bull; __COUNT__ models &bull; counts shown are measured, "?" = not yet measured</span></div></div>
<div id="info" class="p"><b id="nm">Loading…</b><span id="src" style="color:var(--a)"></span>
<div class="g"><div><label>Vertices</label><span id="v">?</span></div><div><label>Triangles</label><span id="t">?</span></div>
<div><label>Joints</label><span id="j">?</span></div><div><label>Animations</label><span id="an">?</span></div>
<div><label>Format</label><span id="fm">?</span></div><div><label>Height</label><span id="h">?</span></div></div>
<div id="st"></div></div>
<div id="bot" class="p"><select id="sel"></select><button id="prev">&#9664;</button><button id="next">&#9654;</button>
<button id="rig" class="on">Skeleton</button><button id="spin" class="on">Spin</button>
<label class="f">Open file<input type="file" id="file" accept=".glb,.gltf,.fbx,.obj"/></label></div>
<script type="importmap">
{"imports":{"three":"https://unpkg.com/three@0.160.0/build/three.module.js",
"three/addons/":"https://unpkg.com/three@0.160.0/examples/jsm/"}}
</script>
<script type="module">
import * as THREE from 'three';
import {OrbitControls} from 'three/addons/controls/OrbitControls.js';
import {GLTFLoader} from 'three/addons/loaders/GLTFLoader.js';
import {FBXLoader} from 'three/addons/loaders/FBXLoader.js';
import {OBJLoader} from 'three/addons/loaders/OBJLoader.js';
const CATALOG = __CATALOG__;
const $ = id => document.getElementById(id);
const fmtN = x => (x === null || x === undefined) ? '?' : Number(x).toLocaleString();
let cur = 0, showRig = true, spin = true, mixer = null, helper = null, url = null;
const clock = new THREE.Clock(), scene = new THREE.Scene();
scene.background = new THREE.Color(0x090d16);
const cam = new THREE.PerspectiveCamera(45, innerWidth / innerHeight, 0.01, 500);
cam.position.set(1.6, 1.3, 2.4);
const ren = new THREE.WebGLRenderer({antialias: true});
ren.setSize(innerWidth, innerHeight); ren.setPixelRatio(Math.min(devicePixelRatio, 2));
ren.outputColorSpace = THREE.SRGBColorSpace; $('c').appendChild(ren.domElement);
const ctl = new OrbitControls(cam, ren.domElement); ctl.target.set(0, 0.9, 0); ctl.enableDamping = true;
scene.add(new THREE.HemisphereLight(0xffffff, 0x334155, 1.6));
const key = new THREE.DirectionalLight(0xffffff, 2.2); key.position.set(3, 6, 4); scene.add(key);
scene.add(new THREE.GridHelper(10, 20, 0x38bdf8, 0x1e293b));
const stage = new THREE.Group(); scene.add(stage);
function clear() { stage.clear(); helper = null; mixer = null; }
function frame(model, anims, note) {
  const box = new THREE.Box3().setFromObject(model), size = new THREE.Vector3(); box.getSize(size);
  const realH = size.y;
  const m = Math.max(size.x, size.y, size.z); if (m > 0) model.scale.multiplyScalar(1.75 / m);
  const b2 = new THREE.Box3().setFromObject(model), c = new THREE.Vector3(); b2.getCenter(c);
  model.position.x -= c.x; model.position.z -= c.z; model.position.y -= b2.min.y; stage.add(model);
  let v = 0, t = 0; const bones = new Set();
  model.traverse(o => { if (o.isMesh) { const n = o.geometry.attributes.position.count; v += n;
    t += o.geometry.index ? o.geometry.index.count / 3 : n / 3; }
    if (o.isSkinnedMesh) o.skeleton.bones.forEach(x => bones.add(x.name)); if (o.isBone) bones.add(o.name); });
  $('v').textContent = fmtN(v); $('t').textContent = fmtN(Math.round(t)); $('j').textContent = fmtN(bones.size);
  $('an').textContent = fmtN(anims ? anims.length : 0); $('h').textContent = realH.toFixed(3) + ' (file units)';
  helper = new THREE.SkeletonHelper(model); helper.visible = showRig; stage.add(helper);
  if (anims && anims.length) { mixer = new THREE.AnimationMixer(model); anims.forEach(a => mixer.clipAction(a).play()); }
  $('st').innerHTML = `<span class="ok">&#10003; ${note} — counts measured in the browser</span>`;
}
async function load(i) {
  const it = CATALOG[i]; if (!it) return; clear();
  $('nm').textContent = it.label; $('src').textContent = it.archive; $('fm').textContent = it.format;
  $('v').textContent = fmtN(it.vertices); $('t').textContent = fmtN(it.triangles);
  $('j').textContent = fmtN(it.joints); $('an').textContent = fmtN(it.animations); $('h').textContent = '?';
  $('st').innerHTML = '<span>Streaming…</span>';
  try {
    const r = await fetch(`/stream_model?id=${it.id}`);
    if (!r.ok) throw new Error(`HTTP ${r.status}: ${await r.text()}`);
    const buf = await r.arrayBuffer(), f = it.format.toUpperCase();
    if (f === 'GLB' || f === 'GLTF' || f === '3MF') new GLTFLoader().parse(buf, '', g => frame(g.scene, g.animations, f), e => fail(e));
    else if (f === 'FBX') { const o = new FBXLoader().parse(buf, ''); frame(o, o.animations, 'FBX'); }
    else if (f === 'OBJ') frame(new OBJLoader().parse(new TextDecoder().decode(buf)), [], 'OBJ');
    else throw new Error('unsupported format ' + f);
  } catch (e) { fail(e); }
}
function fail(e) { console.error(e); $('st').innerHTML = `<span class="warn">Could not load: ${String(e.message || e)}</span>`; }
const sel = $('sel');
CATALOG.forEach((it, i) => { const o = document.createElement('option'); o.value = i;
  o.textContent = `[${i + 1}/${CATALOG.length}] ${it.label}`; sel.appendChild(o); });
sel.onchange = e => load(cur = +e.target.value);
$('prev').onclick = () => { cur = (cur - 1 + CATALOG.length) % CATALOG.length; sel.value = cur; load(cur); };
$('next').onclick = () => { cur = (cur + 1) % CATALOG.length; sel.value = cur; load(cur); };
$('rig').onclick = e => { showRig = !showRig; e.target.classList.toggle('on', showRig); if (helper) helper.visible = showRig; };
$('spin').onclick = e => { spin = !spin; e.target.classList.toggle('on', spin); };
$('file').onchange = e => { const f = e.target.files[0]; if (!f) return; if (url) URL.revokeObjectURL(url);
  url = URL.createObjectURL(f); clear(); $('nm').textContent = f.name; const x = f.name.split('.').pop().toLowerCase();
  if (x === 'glb' || x === 'gltf') new GLTFLoader().load(url, g => frame(g.scene, g.animations, f.name), undefined, fail);
  else if (x === 'fbx') new FBXLoader().load(url, o => frame(o, o.animations, f.name), undefined, fail);
  else if (x === 'obj') new OBJLoader().load(url, o => frame(o, [], f.name), undefined, fail); };
addEventListener('resize', () => { cam.aspect = innerWidth / innerHeight; cam.updateProjectionMatrix(); ren.setSize(innerWidth, innerHeight); });
if (CATALOG.length) load(0); else $('nm').textContent = 'No models found in the scanned folders';
(function tick() { requestAnimationFrame(tick); const d = clock.getDelta(); if (mixer) mixer.update(d);
  if (spin) stage.rotation.y += 0.007; ctl.update(); ren.render(scene, cam); })();
</script></body></html>
"""

PUBLIC_KEYS = ("id", "label", "archive", "format", "vertices", "triangles", "joints", "animations")


def hud_html(assets: list, zip_count: int) -> str:
    catalog = [{k: a.get(k) for k in PUBLIC_KEYS} for a in assets]
    js = json.dumps(catalog).replace("</", "<\\/")  # never let a label close the script tag
    return (HUD_TEMPLATE.replace("__CATALOG__", js).replace("__VERSION__", VERSION)
            .replace("__ZIPS__", str(zip_count)).replace("__COUNT__", str(len(assets))))


def make_handler(hud_dir: str, assets: list):
    class Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=hud_dir, **kw)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path != "/stream_model":
                return super().do_GET()
            try:
                i = int(urllib.parse.parse_qs(parsed.query).get("id", ["-1"])[0])
            except ValueError:
                return self.send_error(400, "bad id")
            if not 0 <= i < len(assets):
                return self.send_error(404, "asset id out of range")
            asset = assets[i]
            try:
                data = read_asset_bytes(asset)
                if asset["format"] == "3MF":
                    data = conv.convert_3mf(data, os.path.splitext(os.path.basename(asset["inner_path"]))[0])["glb"]
            except conv.Mesh3MFError as exc:
                return self.send_error(422, str(exc))
            except (OSError, KeyError, zipfile.BadZipFile) as exc:
                return self.send_error(500, f"{type(exc).__name__}")
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass
    return Handler


def start_hud_server(hud_dir: str, assets: list, open_browser: bool = True):
    class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
        allow_reuse_address = True
        daemon_threads = True
    server = Server(("127.0.0.1", 0), make_handler(hud_dir, assets))
    url = f"http://127.0.0.1:{server.server_address[1]}/index.html"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"\n[HUD] 3-D Studio HUD: {url}")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:  # browser launch is optional on Pydroid
            pass
    return server, url


# ============================================================================ packaging
def unique_arcname(base_dir: str, fname: str, used: set) -> str:
    stem, ext = os.path.splitext(fname)
    arc = f"{base_dir}/{fname}"
    n = 1
    while arc in used:
        arc = f"{base_dir}/{stem}_dup{n}{ext}"
        n += 1
    used.add(arc)
    return arc


def build_pack(search_dirs=None, out_dir: str = ".", include_originals: bool = False,
               target_height_m: float | None = None, timestamp: str | None = None) -> dict:
    ts = timestamp or datetime.now().strftime("%Y%m%d_%H%M%S")
    ws = os.path.abspath(os.path.join(out_dir, WORKSPACE_NAME))
    cfg, conv_dir, hud_dir = (os.path.join(ws, d) for d in ("Studio_Configs", "Converted_3MF", "HUD"))
    for d in (cfg, conv_dir, hud_dir):
        os.makedirs(d, exist_ok=True)

    assets, zip_count, scan_errors = discover_models(search_dirs)

    converted = []
    for a in assets:
        if a["format"] != "3MF":
            continue
        base = re.sub(r"[^A-Za-z0-9_.-]", "_", os.path.splitext(os.path.basename(a["inner_path"]))[0])
        try:
            res = conv.convert_3mf(read_asset_bytes(a), base, target_height_m)
        except conv.Mesh3MFError as exc:
            converted.append({"source": a["label"], "error": str(exc)})
            continue
        sub = os.path.join(conv_dir, base)
        os.makedirs(sub, exist_ok=True)
        with open(os.path.join(sub, base + ".obj"), "w", encoding="utf-8") as fh:
            fh.write(res["obj"])
        with open(os.path.join(sub, base + ".fbx"), "w", encoding="utf-8") as fh:
            fh.write(res["fbx"])
        with open(os.path.join(sub, base + ".glb"), "wb") as fh:
            fh.write(res["glb"])
        a.update(vertices=res["report"]["vertices"], triangles=res["report"]["triangles"],
                 joints=0, animations=0, measured=True)
        rep = dict(res["report"], source=a["label"])
        with open(os.path.join(sub, "report.json"), "w", encoding="utf-8") as fh:
            json.dump(rep, fh, indent=2)
        converted.append(rep)

    public = [{k: v for k, v in a.items() if k != "disk_path"} for a in assets]
    manifest = {
        "studio": "Edon 3-D Labs & Studio", "version": VERSION, "build": ts,
        "zip_archives_scanned": zip_count, "models_found": len(assets), "scan_errors": scan_errors,
        "budget": budget_summary(assets, converted), "converted_3mf": converted,
        "models": public, "scene": scene_layout(assets),
    }
    files = {
        "studio_manifest.json": manifest,
        "rig_plans.json": [rig_plan(a) for a in assets],
        "animation_plans.json": [animation_plan(a) for a in assets],
        "cutscene_plan.json": cutscene_plan(assets),
    }
    for name, data in files.items():
        with open(os.path.join(cfg, name), "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2)
    with open(os.path.join(hud_dir, "index.html"), "w", encoding="utf-8") as fh:
        fh.write(hud_html(assets, zip_count))

    zip_path = os.path.join(os.path.abspath(out_dir), f"{OUTPUT_PREFIX}{ts}.zip")
    used, packed = set(), set()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _, fnames in os.walk(ws):
            for fn in sorted(fnames):
                full = os.path.join(root, fn)
                arc = os.path.relpath(full, os.path.dirname(ws)).replace(os.sep, "/")
                used.add(arc)
                zf.write(full, arc)
        if include_originals:
            for a in assets:
                p = a["disk_path"]
                if p and p not in packed and os.path.isfile(p):
                    packed.add(p)
                    arc = unique_arcname(f"{WORKSPACE_NAME}/Original_Archives", os.path.basename(p), used)
                    stored = p.lower().endswith((".zip", ".glb", ".3mf", ".png", ".jpg"))
                    zf.write(p, arc, compress_type=zipfile.ZIP_STORED if stored else zipfile.ZIP_DEFLATED)
    return {"zip": zip_path, "workspace": ws, "hud_dir": hud_dir, "assets": assets,
            "zip_count": zip_count, "manifest": manifest, "originals_packed": len(packed)}


def print_summary(result: dict) -> None:
    assets = result["assets"]
    print("=" * 72)
    print(f"  EDON 3-D LABS & STUDIO v{VERSION} — {result['zip_count']} zips, {len(assets)} models")
    print("=" * 72)
    for i, a in enumerate(assets[:60], 1):
        tris = "?" if a["triangles"] is None else f"{a['triangles']:,}"
        print(f" [{i:02d}] {a['label'][:44]:<44} {a['format']:<4} tris {tris}")
    b = result["manifest"]["budget"]
    print(f"Measured triangles: {b['measured_total']:,} / {b['ceiling']:,}  "
          f"(unmeasured models: {b['unmeasured_assets']}, certified: {b['certified']})")
    print(f"Pack: {result['zip']}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Edon 3-D Labs & Studio packager and HUD")
    ap.add_argument("--scan", action="append", help="folder to scan (repeatable); default: device folders")
    ap.add_argument("--out", default=".", help="where to write the workspace and pack")
    ap.add_argument("--include-originals", action="store_true", help="embed original archives (large)")
    ap.add_argument("--target-height", type=float, default=None, help="scale converted 3MF to this height (m)")
    ap.add_argument("--no-hud", action="store_true", help="do not start the local HUD server")
    a = ap.parse_args(argv)
    result = build_pack(a.scan, a.out, a.include_originals, a.target_height)
    print_summary(result)
    if not a.no_hud:
        server, _ = start_hud_server(result["hud_dir"], result["assets"])
        try:
            input("\n[HUD LIVE] Press Enter to stop the HUD...\n")
        except EOFError:
            pass
        finally:
            server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
