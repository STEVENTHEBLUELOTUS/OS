# V9.10 texture re-bake: PARKED (Sigma's correction, 2026-12-16)

**Local only, not pushed.** Sigma's 12-16 correction (relayed by Steven) moved the focus to the map maker and neural
training: "deprioritize further character / re-bake work". This note records where the re-bake stopped, so the code
in the tree has its evidence. Nothing was added to it after the redirect. Current work: `../v910_map_training/`.

**What exists.** An opt-in tool, not a default anywhere:
- `edon_studio/edon_rebake.py`;
- `acceptance/texture_rebake.py` (re-bake), `acceptance/texture_fidelity.py` (measure);
- `acceptance/blender_albedo_views.py` (lit and albedo-only views for a person's grade);
- `acceptance/blender_plain_decimate.py` (plain decimated validation targets, never game builds).

Kit 9.10 adds its self-test (`rebake`). Tests: `edon_studio/tests/test_rebake_v910.py` (10) on the SYNTHETIC leg
fixture `tests/rebake_synth.py`.

**Why it was built.** big3's white wedges on the shorts' hem and side stripe are the white trim stretched by the
decimation. They are in the albedo-only render and in the V9.5 render made before the texture cap, so the cap and the
gutter do not cause them.

**Real file: big3.** The source is the delivered 4,300 build; big3's master is in zip 02, not received. Targets were
made from it with `blender_plain_decimate.py` at 2,400, 1,200 and 600. Fidelity is the max-channel colour difference
from the source at 40,000 surface points (`measurements/`).

| Target | Mean, before → after | p99, before → after | Surface off by > 0.25 | White triangles |
|---|---|---|---|---|
| 2,400 | 0.0005 → 0.0008 | 0.0118 → 0.0157 | 0.01% → 0.02% | 5 → 5 |
| 1,200 | 0.0034 → 0.0022 | 0.0745 → 0.0431 | 0.26% → 0.08% | 6 → 5 |
| 600 | 0.0114 → 0.0047 | 0.1961 → 0.0824 | 0.65% → 0.15% | 6 → 5 |

- Self re-bake (source = target = the 4,300 build): fidelity 0 before; after, mean 0.0002, p99 0.0039 and 0.01% off
  by more than 0.25. That is the re-bake's own resampling error.
- Only image bytes change: every other buffer view is byte-identical in all four runs.

**Open, when the lane resumes:**
- **2,400 is slightly worse** (mean 0.0005 → 0.0008, p99 0.0118 → 0.0157). At a mild reduction the re-bake's own
  resampling error (0.0002 / 0.0039 in the self run) outweighs what it fixes. The next step is a gate that keeps the
  original image when the re-bake does not improve fidelity; it is not built.
- The real case, big3's master (100,000 triangles) → its 4,300 build, needs the master (zip 02).
- Steven's visual grade of the re-baked builds.
