# Meshy batch 1 (5 zips, 20 files): intake and rigging pilot (2026-12-08)

Zips: Meshy_DOS, Meshy_SEIS, Meshy_UNO, Meshy_SIETE, zinc. No key files. Audit (`audit_20_files.json`): 20 distinct files
(SHA-256), 7,442,957 triangles measured, all UNRIGGED (0 joints, 0 clips). Several are one character in several formats.
Raw sizes: DOS glb 429k tris; SEIS glb 707k; UNO 11 low-poly (13-15k tris) plus two 3MF at 0.7-1.2M; SIETE and zinc 0.85-0.98M.
No file is named Leo; the "perfected Leo" is not in these five zips.

## Pilot: SEIS (Puerto Rico shirt) through the existing pipeline
decimate_glb (707,006 -> 1,690 tris, PS2 NEAREST, 256 px) then transfer_rig onto UAL65 (65 joints, 43 template clips).
Khronos 0 errors / 1 warning (no tangents). Deformation screen: **2/43 pass**. Renders (`seis_pilot_rigged_FAILED.png`):
the clustering decimation smears the texture, the shirt tears away from the torso and the arms/shoulders break.
Rig transfer reported mean nearest-surface distance 7.6 cm (max 33 cm), i.e. a poor skeleton fit.
Conclusion: vertex clustering plus nearest-surface weight transfer is not good enough for these characters.
Needed: quadric decimation with texture baking (Blender), joint placement fitted to each body, per-part weights, then the gated weight lab.
