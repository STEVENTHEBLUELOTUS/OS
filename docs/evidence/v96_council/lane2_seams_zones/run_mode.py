"""Run the Fix #11 Blender stage on the seam fixture in one mode and measure the result (scratch harness)."""
import json, subprocess, sys, time
from pathlib import Path
REPO = Path(__file__).resolve().parents[4] / 'edon_studio'
sys.path.insert(0, str(REPO / 'tests')); sys.path.insert(0, str(REPO))
import seam_synth as ss
W = Path(sys.argv[1]); name = sys.argv[2]; budget = sys.argv[3]; extra = sys.argv[4:]
import os
FIG = os.environ.get('FIG', 'seam_fig')
src = W / f'{FIG}.glb'; info = json.loads((W / f'{FIG}_info.json').read_text())
import edon_uv_cover as uc
P0, UV0, F0 = ss.read_glb_mesh(src.read_bytes()); MASK = uc.coverage_mask(UV0, F0)
out, rep = W / f'{name}.glb', W / f'{name}_report.json'
t = time.time()
r = subprocess.run(['blender', '-b', '--factory-startup', '--python', str(REPO / 'acceptance' / 'blender_region_decimate.py'),
                    '--', str(src), str(out), str(rep), '--budget', budget] + extra, capture_output=True, text=True, timeout=5400)
R = json.loads(rep.read_text())
m = {'mode': name, 'args': extra, 'exit': r.returncode, 'seconds': round(time.time() - t, 1), 'result': R.get('result'),
     'gates': R.get('gates'), 'final_triangles': R.get('final_triangles'), 'achieved': R.get('achieved'),
     'density': R.get('density_normalization'), 'uv_seams': R.get('uv_seams'),
     'zones': {k: R.get('joint_zones', {}).get(k) for k in ('raw', 'goals', 'achieved', 'split_note')}}
if out.exists():
    P, UV, F = ss.read_glb_mesh(out.read_bytes())
    m['cross_island_triangles'] = ss.cross_island_triangles(UV, F)
    m['cover_glb'] = uc.report(MASK, UV, F, P)
    for s in ('l', 'r'):
        h = info['hands'][s]
        m[f'hand_tris_{s}'] = ss.hand_triangles(P, F, h)
        m[f'finger_runs_mid_{s}'] = ss.finger_runs(P, F, h, 0.12)
        m[f'finger_runs_tip_{s}'] = ss.finger_runs(P, F, h, 0.15)
else:
    m['stderr_tail'] = r.stderr[-1500:]
(W / f'{name}_metrics.json').write_text(json.dumps(m, indent=1, default=str))
print(json.dumps({k: m.get(k) for k in ('mode', 'result', 'final_triangles', 'cross_island_triangles', 'hand_tris_l', 'hand_tris_r',
                                        'finger_runs_mid_l', 'finger_runs_mid_r', 'seconds')}), json.dumps(m.get('cover_glb')), json.dumps({k: (m.get('uv_seams') or {}).get(k) for k in ('source_seam_vertices', 'normalized_seam_vertices', 'result_seam_vertices', 'result_cover')}))
