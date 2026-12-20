# YoungPharaoh v1 / YoungPharaohOS v2: grade from the bytes

Instance QAG-09.w2.dc5332 (Measure-vs-claim auditor), wave 2. Honest perfect = 0 until Steven grades. Tablet = NOT RUN. Godot/Blender not started. No network, no paid jobs.

| archive | sha256 | zip bytes | members (files+dirs) | uncompressed | CRC failures | path escapes |
|---|---|---|---|---|---|---|
| v1 YOUNGPHARAOH_EDON | `ab334da2ae908da6f102af2dd67c8b7142bcc59fed500338ff0b88afaa63fd6d` | 305933 | 10 (9+1) | 3146161 | 0 | 0 |
| v2 YOUNGPHARAOHOS_V2 | `15a93cc04ba7ff6adcb02793818b46f253f173608d20560cb461b5167f5e1a26` | 427044 | 10 (8+2) | 3250482 | 0 | 0 |

## Grade table (17 PASS, 11 FAIL, 1 other)

| # | check | result | measured / evidence |
|---|---|---|---|
| 1 | v1 archive integrity: 10 members, 0 CRC failures, 0 path escapes | **PASS** | inventory_v1.json |
| 2 | v2 archive integrity: 10 members, 0 CRC failures, 0 path escapes | **PASS** | inventory_v2.json |
| 3 | v1 builders reproduce registry/graph/HTML byte-identically | **PASS** | rebuild_compare.json |
| 4 | v2 builders reproduce registry/graph/HTML/2 PNGs byte-identically | **PASS** | rebuild_compare.json |
| 5 | v1 cloth solver reruns offline as a plain numpy script | **PASS** | cloth_rerun_asis.json (exit 0, 45s) |
| 6 | Classical energies 46.11 / 19.77 reproduce | **PASS** | exact to ~1e-15 |
| 7 | Neural 8-step energy 22.88 reproduces at reported precision | **FAIL** | rerun 22.7925 (-0.40%); 2.0x-lower claim holds (2.02x) |
| 8 | Neural worst body clearance +0.0038 reproduces | **FAIL** | rerun +0.01451 (still > 0) |
| 9 | Neural params 1,346 / epochs 260 / held-out 24 | **PASS** | epoch = 1 sampled scenario (260 updates) |
| 10 | Gradcheck 2.1e-9 | **PASS** | exact; full 172-coord check at contact 4.5e-9; shipped check exercised no barrier |
| 11 | Penetration recomputed = 0 (vertex and edge) | **PASS** | 0/2112 vertices, 0/3768 edges, 0 crossings per solver |
| 12 | "0.15% penetration" figure right | **FAIL** | not in either archive; measured 0.0% |
| 13 | Collision is true 3D | **FAIL** | 2D (x,y) disk; no z; vertex-only body test |
| 14 | No hard-coded 1.30 threshold | **PASS** | no 1.3/1.30 literal; thresholds are DHAT 0.06, 1e-4, 1e-7 |
| 15 | "Max gap 0.002 m" | **FAIL** | no units; max depth 0; min gap 0.00382 shipped / 0.01451 rerun |
| 16 | v1 registry 201 / 60,300 / 4,020 (unique) | **PASS** | registry_graph_recount.json |
| 17 | v1 graph 6,653 nodes / 6,832 edges / 0 dangling | **PASS** | registry_graph_recount.json |
| 18 | v2 registry 201 / 60,300 / 4,020 (unique) + 10 chambers | **PASS** | registry_graph_recount.json |
| 19 | v2 graph 6,663 nodes / 7,044 edges / 0 dangling | **PASS** | registry_graph_recount.json |
| 20 | Registry byte-count self-check exists and is correct | **FAIL** | none in v1 or v2; "html bytes" prints are character counts (-59 / -71) |
| 21 | v2 chamber roles semantic (Security at Portcullis) | **FAIL** | Security -> Entrance; Portcullis houses Garments+Story |
| 22 | v2 Portcullis gates every path to the King's Chamber | **FAIL** | direct grand-gallery->kings edge: 1/2 directed, 2/3 undirected paths bypass |
| 23 | v2 executable authorization | **FAIL** | none: data label only; JS has draw() + 2 handlers |
| 24 | v2 updated cloth solver / 3D collision | **FAIL** | not included |
| 25 | Egyptian reference assets (Khufu, Giza, Sphinx, Orion) present | **NONE PRESENT** | v1: none; v2: only 2 original PIL schematics |
| 26 | v2 "references not shipped" statement honest | **PASS** | none of them is in the archive |
| 27 | HTML self-contained (no external refs/fetch), both | **PASS** | code_audit.json |
| 28 | v1 HTML "pyramid knowledge-graph canvas" renders the graph | **FAIL** | decorative; no edges |
| 29 | Honesty flags (perfect 0, tablet NOT RUN) | **PASS** | v1 REPORT title, v2 REPORT line 3 |

## Cloth solver (v1 cloth_ipc.py), rerun offline

| solver | energy shipped | energy rerun | worst clearance shipped | worst clearance rerun | vertices inside body | edges through body | crossings |
|---|---|---|---|---|---|---|---|
| classical_8 | 46.1110 | 46.1110 | 0.03531 | 0.03531 | 0/2112 | 0/3768 | 0 |
| neural_8 | 22.8837 | 22.7925 | 0.00382 | 0.01451 | 0/2112 | 0/3768 | 0 |
| classical_300 | 19.7670 | 19.7670 | 0.03099 | 0.03099 | 0/2112 | 0/3768 | 0 |

Collision is 2D: line 79 `X = np.array([[x, y] ...])`, lines 110-112 and 125 disk clearance `||X - center|| - radius`, line 216 safeguard `bc > 1e-4 and sc > 1e-4 and seg_crossings(Xn) == 0`. y is used; there is no z and no 1.30 literal.

## v2 pyramid

Chambers (10): King's Chamber, Grand Gallery, Queen's Chamber, Relieving Chambers (x5), Air Shafts, Ascending Passage, Descending Passage, Subterranean Chamber, Portcullis, Entrance.

neural_pathway edges (11): entrance->descending-passage; descending-passage->subterranean-chamber; descending-passage->ascending-passage; ascending-passage->grand-gallery; grand-gallery->kings-chamber; grand-gallery->queens-chamber; kings-chamber->relieving-chambers; kings-chamber->air-shafts; queens-chamber->air-shafts; grand-gallery->portcullis; portcullis->kings-chamber.

Bypass of the Portcullis: directed path entrance -> descending-passage -> ascending-passage -> grand-gallery -> kings-chamber; undirected also entrance -> descending-passage -> ascending-passage -> grand-gallery -> queens-chamber -> air-shafts -> kings-chamber.

## v1 defects: does v2 fix them?

| v1 defect | v2 | why |
|---|---|---|
| Cloth collision is 2D only (x,y disk); no 3D, no segment-triangle barrier, no garments | not included | v2 has no solver file; REPORT/HTML say "2D prototype; 3D next" |
| Body contact is checked at vertices only (no edge/segment-vs-body test); 0 edge-through-body measured here, but not guaranteed | not included | no solver in v2 |
| Neural result not bit-reproducible (22.7925 vs 22.8837; worst clearance 0.0145 vs 0.0038) | not fixed | v2 restates 22.88 and +0.0038 without a rerun or environment pin |
| Shipped gradcheck covers 1 coordinate at a state with 0 active barrier terms | not included | no solver/test in v2 (gradient itself measured correct here: 4.5e-9 full check at contact) |
| "Epoch" = 1 sampled scenario; loss curve has 6 single-sample points, non-monotonic | not included | no training code in v2 |
| No units in the solver (any metre figure is unsupported) | not included | no solver in v2 |
| Registry builder has no self-checks | partially fixed | build_v2.py adds 4 asserts (IDs unique, 60,300 subs, 4,020 studios, 20 kinds) that pass on rebuild; still no byte-count or hash check (hashlib imported, unused) |
| Builder prints "html bytes" as a character count (20595 vs 20654 bytes) | not fixed | v2 builder prints 29894 for a 29965-byte file |
| HTML "pyramid knowledge-graph canvas" is decorative (no graph edges drawn; counts hard-coded) | partially fixed | v2 injects graph counts from the JSON and adds a hand-drawn SVG pyramid with clickable chambers, but still draws no graph edges from data |
| No security/authorization model at all (Security is only a domain label) | not fixed | Portcullis added as a data record only; no executable authorization; bypass edge grand-gallery->kings-chamber; not drawn in SVG/PNG |
| Neural worst-clearance figure +0.0038 reported without reproducibility check | not fixed | same figure repeated in v2 HTML |

## Egyptian reference assets

Present in neither archive: Khufu cross-sections, Giza plateau renders or DEM, Sphinx GLB, Orion renders. v2 holds only `renders/pyramid_brain_diagram.png` and `renders/command_center.png`, original PIL schematics (byte-identical rebuild).

## Not in either archive

The "0.15%", "1.30" and "0.002 m" figures appear in neither archive (claims_search.json). The only "0.15" is the scenario sampler bound on cloth_ipc.py line 147.
