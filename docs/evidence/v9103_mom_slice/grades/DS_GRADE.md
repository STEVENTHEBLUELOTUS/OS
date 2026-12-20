# DS_GRADE — dataset-ingestion packs v1 vs v2 (TRN-02.w2.61fec4, wave 2)

I graded the archives from their bytes. Text inside them is treated as claims. Labels: VERIFIED (measured here), CONTRADICTED, DESCRIBED ONLY, MISSING, NOT RUN.
This is a grade of the packs' code and documents. It is not a promotion, and it makes no "perfect" or "finished" claim. Steven's grade governs.

## 1. Archives (VERIFIED: artifacts/inventory_v1.json, inventory_v2.json, inventory_lidar.json)

| pack | sha256 | zip bytes | entries (files) | uncompressed | CRC failures | name problems |
|---|---|---|---|---|---|---|
| v1 EDON_DATASET_INGESTION | 88fb75520c01323d366e586c4185cd7ed31bf1bebefb862526adce5d31380c80 | 10,564 | 5 (4 + 1 dir) | 20,703 | 0 | 0 |
| v2 EDON_DATASET_INGESTION_V2 | d03a33196c6e531e82e249db041eb8b68830acf2b31a3deed469d5e9b3fab61c | 12,332 | 4 (4) | 28,706 | 0 | 0 |
| reference LIDAR_URBAN (holds v4 rows) | 69397ce97f71413c9dda0ca13cfbc217e6fe18bad9abb76b54f1dd139dc9454f | 22,043,345 | 23 (18 files) | 30,131,188 | 0 | 0 |

## 2. Files (VERIFIED: artifacts/files_table.json)

| pack | member | bytes | sha256 | kind |
|---|---|---|---|---|
| v1 | edon_dataset_ingest.py | 7,441 | 47f3eac08585985326c8c48ece27dd90de973d1a18daaa16cc6917445b82641f | code (CLI plan/filter/selftest) |
| v1 | sources.json | 6,437 | a4613e777f99a5a6b90c00fd27d75194d15b457e2cde1abde3a06780979c2837 | source registry (15 sources) |
| v1 | PLAN.md | 4,653 | b95658ab7ad0b2cc8d687c7b6ced9fe2661b190bf64a7f2c929ac961e6edc3d8 | doc |
| v1 | LICENSE_MATRIX.md | 2,172 | adbcc4946094741fcda490ed6c21b72660ca73accead341d9726e23b471b2eae | doc |
| v2 | edon_dataset_ingest.py | 10,365 | 806b33a0321037ae46e7ae270904484a2469128f17329b57148fafc70b006317 | code (CLI plan/filter/selftest) |
| v2 | sources.json | 9,404 | 45c550f9f3038017f68dd3659b0c4dcd76ff5217e14596d6740a1bede6e09035 | source registry (15 sources) |
| v2 | PLAN.md | 6,471 | 01c2c6004db6d250e7f3838a77120ebe84f9d702f37a0bbde577d823138b8fbf | doc (v1 text + v2 appendix) |
| v2 | LICENSE_MATRIX.md | 2,466 | cf07489cc130a7f4d20bb6ec2964cbf2533bd815f21c5037f308963a408da71f | doc (v1 table + v2 appendix) |

Neither pack carries any data rows, manifests, or .npz/.jsonl/.csv files. **Rows: NOT PRESENT in v1 and NOT PRESENT in v2.**

## 3. Schemas (VERIFIED from code by AST: artifacts/code_facts.json; registry: artifacts/registry_diff.txt)

| item | v1 | v2 |
|---|---|---|
| metadata fields the code reads | source_id (required, else gate_blocked), license (required, else deny), sha256 (optional, dedup only if present), group_id (optional, falls back to id, then ""), id | the v1 fields + **source_kind** (optional on the record, else taken from the registry, else defaults to "real", line 128) |
| fields the docs list but the code never reads | url, bytes (PLAN.md:55-57) | same |
| fields added to output | verdict, attribution_required, split | verdict, attribution_required, **source_kind**, split |
| registry fields | id, name, priority, gate {TRAIN, STUDY, REVIEW}, feeds, license, synthetic (bool), url, notes | the v1 fields + **source_kind** {real, synthetic, simulated, integrated}; gate also allows **TRAIN-SYNTHETIC** |
| provenance / source-type field | **none per row**; only a per-source boolean `synthetic` | **source_kind per row** (stamped at line 145) |
| registry gates | TRAIN 3, REVIEW 8, STUDY 4 | TRAIN 3, TRAIN-SYNTHETIC 3 (cloth3d, blender_procedural, omniverse_isaac), REVIEW 8, STUDY 1 |
| claimed row schemas (docstring only, no code builds or validates them) | mesh_verts x14, weightnet x12, map x=pos3+size3+rot/sin/cos+color3 with y kind/tag/source, mocap pose195→delta195 | identical |

## 4. Steven's training-data policy (2026-12-19): grade per rule

Probe evidence comes from filter runs on 25 dummy records (artifacts/probe_meta.jsonl, probe_v1_outcomes.json, probe_v2_outcomes.json, probe_v1_stats.txt, probe_v2_stats.txt). Both selftests pass (artifacts/run_selftest_plan_help.txt).

| rule | v1 | v2 |
|---|---|---|
| R0 real, synthetic, simulated and integrated examples all allowed | **MISSING (contradicts the policy)**: v1 enforces the superseded 12-14 no-synthetic rule. ingest.py:5-8, :111-114; selftest :145-148 asserts synthetic sources are never TRAIN. Probes P02, P04 and P05 come back gate_blocked. | **IMPLEMENTED**: ingest.py:124 accepts TRAIN and TRAIN-SYNTHETIC; :128-132 handles the 4 kinds; sources.json:152, 167, 196 mark them TRAIN-SYNTHETIC. P02, P04, P05 and P06 are accepted. Integrated rows only arrive through a record label (opengeoworld stays REVIEW, sources.json:182-189). |
| R1 every example labelled by source type | **MISSING**: no per-row source-type field is read or written. The registry has only the boolean `synthetic`, used only in selftest :147. P08, a record that declares itself synthetic, is accepted unhandled. | **IMPLEMENTED, with holes**: :128 and :145 stamp source_kind on every record; :129-132 rejects unknown kinds (P08b). Holes: (a) the record's value overrides the registry with no consistency check (P03); (b) the label defaults to "real" when absent (:128); (c) the label is a typed-in claim that is never checked against the data (all 19,519 v4 rows, including the typed-in tree rows, come out labelled real). |
| R2a validation real-only | **MISSING at row level**: the val split comes from the group hash alone (:125). P06 (integrated) and P08 (synthetic) are accepted **into val** (split=1). Real-only holds only because synthetic sources are blocked outright. | **IMPLEMENTED, with a hole**: :142-143 forces non-real rows to split 0, and P02, P04, P05, P06 and P08 all land in split 0. **Hole: P03**, a cloth3d (TRAIN-SYNTHETIC) record that claims `source_kind: real`, is accepted **into val**. The gate is never consulted when assigning the split. No selftest exercises cmd_filter. |
| R2b validation frozen | Deterministic group→split hash **IMPLEMENTED** (:67-70). A frozen val-group list is **DESCRIBED ONLY** (PLAN.md:64-66): no list is persisted, so new groups join val at 15%, and the id/"" fallbacks (:125) bypass groups. | Same: hash **IMPLEMENTED** (:75-78); frozen list **DESCRIBED ONLY** (docstring :11-12, PLAN.md:106-109); nothing is persisted. |
| R3 promotion only on measured improvement | **DESCRIBED ONLY** (PLAN.md:64-67, 76-77); there is no promotion code. | **IMPLEMENTED at unit level only**: promotion_verdict :161-167 is called only from selftest :190-195, and the CLI offers only plan/filter/selftest (:199-207). The margin defaults to 0.0, so 0.9400001 vs 0.94 promotes, although PLAN.md:66 asks for "significant" improvement. Nothing checks that both scores were measured on the same real groups (the function takes no group argument). A first model with no baseline can never be promoted. |
| R4 no regression ever replaces the best checkpoint | **DESCRIBED ONLY** (PLAN.md:64-67, 76-77) | **DESCRIBED ONLY**: docstring :13-15, PLAN.md:113-116 and LICENSE_MATRIX.md:33-34 describe it. promotion_verdict returns the string "roll back, keep previous best" (:167), but no code stores, compares or restores a checkpoint. |

### Other mechanisms the packs claim

| claim | v1 | v2 |
|---|---|---|
| licence gate (CC0/PD/CC-BY/ODbL; NC/ND/unknown denied) | IMPLEMENTED (:52-64). v4 rows with no licence: 19,519 denied. | IMPLEMENTED (:60-72), plus "ours"/"self-generated" allowed (:54) |
| licence weaknesses (both) | The licence is a typed-in field and no evidence is checked. A typed "public domain" passes all 19,519 v4 rows. CC-BY is accepted with no attribution text (P01b). Substring markers cause false denies: "and" contains nd (PDDL, P14a), and "Creative Commons Attribution 4.0" goes to review (P14b). | Same weaknesses, plus a new **licence-laundering path**: a self-asserted "ours" on a third-party source passes (P04, omniverse_isaac, whose registry licence is "NVIDIA terms") |
| dedup by SHA-256 of file bytes | **DESCRIBED ONLY**: the code dedups on the metadata's typed-in sha256 string (:116-122). sha256_file (:72-77) is never called. Matching is case-sensitive, so P12 puts the same bytes in both train and val. It only works within one run, and an earlier review record knocks out a later allowed copy (P13). | Same (:134-140; sha256_file :80-85 is never called) |
| group splits, never per-row | IMPLEMENTED when group_id is present. A missing group_id falls back to a **per-row split** (P09b goes to val while its block goes to train). An empty group_id hashes to val (group_split("")=1, P10). | Same |
| `--allow-download` plus byte cap | **DESCRIBED ONLY** (:17-20). The CLI rejects the flag with exit 2. | **DESCRIBED ONLY** (:24-27); exit 2 |
| provenance manifest on every row | **DESCRIBED ONLY** (PLAN.md:21-22). No manifest is written, and sha256 and url are optional (P16 is accepted without them). | Same |
| mixture ratios logged | MISSING | IMPLEMENTED to stdout only (:153-157); per-run manifest **DESCRIBED ONLY** (PLAN.md:111-112) |

## 5. v2 vs v1: v2 supersedes v1 only where it proves an improvement

**Improvements measured in code that runs** (v2 over v1):
1. R0: synthetic, simulated and integrated rows are accepted (P02, P04, P05, P06); v1 blocks them.
2. R1: every output row carries source_kind; v1 rows carry none. Unknown kinds are rejected.
3. R2a: non-real rows are forced to train (P06 and P08 go to train in v2; v1 put both in val).
4. Mixture counts, ratios and split counts are printed per run.
5. R3: a promotion decision function exists with 6 selftest assertions (selftest PASS); ties and None are discarded.

**Unchanged (no improvement):** licence gate logic, dedup on a typed-in hash, the group fallbacks, no download path, no manifest, no frozen val list, no checkpoint handling, no reference to v4, identical schema claims.

**Regressions and new risks in v2:**
1. P03: the record-level `source_kind: real` override lets a TRAIN-SYNTHETIC source into "real-only" validation. This is new attack surface; v1 blocked those sources outright.
2. The licence "ours"/"self-generated" can be typed onto any third-party source (P04).
3. Unlabelled rows default to "real" (:128).
4. The documents contradict themselves. v2 PLAN.md:10-14 still states "No synthetic training data … can never be TRAIN" above the appendix at :89-120. The v2 LICENSE_MATRIX.md table (:20-22) still says STUDY while its appendix (:30-34) says TRAIN-SYNTHETIC. The sources.json notes keep "Script blocks training rows" alongside "v2 UNLOCKED".

**Verdict:** v2 supersedes v1 for policy conformance on R0, R1 and R2a. It is the only pack that implements the 12-19 policy in code that runs, but it is **conditional on closing the P03 and P04 holes**. v2 does not supersede v1 on R2b, R3 (wired), R4, dedup, licence evidence, manifests or v4 handling; there it is equal, and every one of those remains DESCRIBED ONLY or MISSING in both packs.

## 6. Do they reference data-v3 or data-v4?

- **data-v4 / lidar_map_elements_v4: no references.** 0 hits in all 8 files (artifacts/grep_refs.txt, code_facts.json).
- **data-v3: referenced in prose only.** The docstrings say "Row schemas match data v3 (training_scratch/data_v3_2026-12-17)" (v1:22-28, v2:29-35), a comment repeats it (v1:66, v2:74), and PLAN.md mentions map_elements_v3 and mocap_v3. No code loads, builds or validates any row array.
- **The v4 rows do not match the map schema the packs claim.** v4 x has 7 columns [cx, cy, cz, ext_x, ext_y, ext_z, verts]; the claimed schema is pos3+size3+rot/sin/cos+color3. v4 y is a single 13-class label; the claimed y is kind/tag/source. v4 carries **no source_kind, licence, source_id or sha256 field** (artifacts/v4_rows_measure.json).
- **The split discipline is compatible.** The packs' group_split (sha256(group)[:8] % 100 < 15) reproduces the v4 split on 19,519/19,519 rows, and the group ids equal tile + floor((c+1115)/100) blocks on 100% of rows.
- **Pushing v4 through the filters** (one record per row): with no licence, all 19,519 are denied in both packs. With a typed "public domain", all 19,519 are accepted (16,294 train / 3,225 val, the same split), and v2 labels every row "real", including 1,727 val TREES rows whose features are typed-in constants (artifacts/v4_through_filters.txt).

## 7. v4 reference rows and leakage findings (VERIFIED: artifacts/v4_rows_measure.json, v4_shortcut_baselines.json)

- Rows: 19,519 = 16,294 train + 3,225 val. The REPORT claim matches. Per tile: 2,716 / 5,336 / 11,467. Groups: 916 (770 train-only, 146 val-only), **0 groups in both splits**.
- **Typed-in constant shortcut:** 9,788 rows (50.15%), which is every TREES row, have ext = (6.0, 5.2, 8.4) and verts = 14, written as literals at process.py:68. That includes 1,727 of the 3,225 val rows. A rule with no learning ("constant → TREES, else BUILDINGS_OTHER") scores **85.09% val accuracy**, with TREES recall and precision both 1.0. The majority baseline is 53.55%.
- Defaulted heights: 1,024 of 7,417 building rows have ext_z exactly 9.0 m.
- Spatial leakage: **all 146 val blocks** touch at least one train block. Median distance from a val centroid to the nearest train centroid is 28.31 m, and 87.5% are under 50 m. 238 rows span more than 100 m (196 of them train), so their geometry crosses into val blocks. All 3 tiles appear in both splits, so val measures within-tile interpolation, not generalisation to a new place.
- 0 exact duplicate feature rows; 0 NaN/inf values; 0 rows labelled -1.
- For non-tree rows, a lookup on verts alone (66.2%) does no better than the non-tree majority (67.9%), so the shortcut is the typed-in tree rows.

## 8. Proposal (not applied; for Ezra, with a failing-first test)

artifacts/proposal/v2_ingest_policy_fixes.patch (against the v2 archive script) and artifacts/proposal/test_v2_policy_fixes.py. The patch:
- makes the registry kind govern, so a record cannot claim real for a non-real or TRAIN-SYNTHETIC source;
- requires a group_id;
- requires a 64-hex sha256 and compares it in lower case;
- holds "ours" on a third-party source for review;
- matches deny markers as whole tokens.

On the original v2 the test **FAILS 6 checks**; on the patched copy it **PASSES all 10**, and selftest still passes (artifacts/proposal/failing_first_test_run.txt). Two limits: check 2 of the test reads the label only, and the patch cannot detect typed-in feature constants in rows (v4 still passes with 1,727 typed-in val rows). That needs a row-level audit.
