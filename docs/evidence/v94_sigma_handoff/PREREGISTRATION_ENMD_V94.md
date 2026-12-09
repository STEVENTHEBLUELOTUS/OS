# ENMD V9.4 — full salsa corpus, video-grouped holdout — pre-registration
Written 2026-12-09 before any teacher below was built with the new split and before any candidate was trained.

## What was measured first
- Sigma's corpus `elder_male_salsa_batch2.glb`: MD5 d7a6f698be21a3cb14def166be4157c2 (matches the handoff),
  80 animations = 43 template + 37 `Salsa_*` clips, 6,686 salsa frames, 0 non-finite values, 13 source videos.
- Sigma's original builder (`probes/build_mocap_teacher_v2.py`, recovery package) run on this file with its own
  settings reproduces the teacher ENMD v4 was trained on (`salsa_mocap_teacher_v2.npz`): every numeric array
  within 5.8e-11, metadata identical apart from the source path. So v4 already used this corpus.
- That teacher's split is not video-grouped: 3 of its 4 held-out clips (CQalua51A8M_P2, 4Yl8rDUqW0Y_P3,
  sZdtybCPGqo_P2) share a source video with training clips. v4's held-out score (151.14 mm) was measured on it.

## Split H1 (video-grouped)
Held out: every included clip of videos `jpIJMKjxkQ0` and `CQalua51A8M` (jpIJMKjxkQ0_P2 [tier A],
CQalua51A8M_P1 [B], CQalua51A8M_P2 [B]). Training: the included clips of the other nine videos (21 clips;
4Yl8rDUqW0Y_P3 and sZdtybCPGqo_P2 return to training because their videos are in training anyway).
Rule: the largest video-pure subset of the original holdout that keeps the two multi-clip crowd videos (13 of
the 24 included clips) in training. Builder settings unchanged (tiers, weights, filters, bins, harmonics).
v4's teacher contained CQalua51A8M_P1, so v4 has seen one of the three held-out clips: the comparison below is
tilted toward v4, not toward the candidates.

## Candidates (seeds 876001 and 924001 each)
- R: v4's own recipe from scratch on the H1 teacher (rows/action 700, salsa rows 2700, 100 epochs, lr 0.002).
  The primary family: it has never seen a held-out clip.
- E2: the V9.2.5 E2 recipe (warm start from enmd_v4.npz, lr 0.001, 100 epochs, teacher-velocity skate term on
  all ten actions). Reported, but marked: its warm start saw CQalua51A8M_P1 through v4.

## Gates (a candidate is recommended only if all hold; nothing is promoted automatically)
- G2v (primary, salsa): held-out FK RMS against the H1 held-out teacher < v4's against the same teacher (strict).
  151.14 mm belongs to the old, video-leaking split; it is reported next to the result for continuity but is not
  the comparison, because the held-out clips differ.
- G3: stress battery 22,207 / 22,207.
- G4: worst ground penetration <= v4 + 1 mm.
- G5s: mean per-action FK RMS over the nine synthetic actions < v4.   (salsa is judged by G2v alone, because
- G6s: no synthetic action's FK RMS worse than v4 by more than 5 %.    v4's salsa teacher contains held-out clips)
- G7: mean |planted-foot speed - teacher planted-foot speed| <= v4.
- G8: mean jerk RMS <= 1.10 x v4.
All metrics from `neural/tools/enmd_quality.py` on fixed grids, in a copy of the suite whose salsa teacher is the
H1 teacher (G2v) and in the original suite (G3-G8 synthetic actions; the two agree for synthetic actions).

## Also reported (descriptive, no gate)
Leave-one-video-out over the 11 videos that have included clips: for each video, the distance between the
teacher built without it and that video's own mean cycle, and v4's distance to it (v4 saw every video).
This shows how much of the held-out error is dancer-to-dancer variation and how much v4's split leaks.

## Rules
Originals read-only (the suite's teacher and enmd_v4.npz are never overwritten; every build goes to a new
folder); enmd_v4.npz stays the default unless Steven promotes a candidate that passes every gate.

## Amendment 1 (2026-12-09, before any candidate was trained or evaluated)
Building the H1 teacher as written failed the builder's own sanity check: with 4Yl8rDUqW0Y_P3 and
sZdtybCPGqo_P2 back in training, the right foot's mean rotation winds past the axis-angle limit
("FATAL [all]: axis-angle table failed sanity checks", max |omega| 7.14 rad). Both clips stay out of every
teacher instead (neither trained on nor held out), exactly as they were outside v4's training teacher. The
held-out set is unchanged (jpIJMKjxkQ0_P2, CQalua51A8M_P1, CQalua51A8M_P2); training is v4's 20 training clips
minus CQalua51A8M_P1 (19 clips). Gates and candidates unchanged.
