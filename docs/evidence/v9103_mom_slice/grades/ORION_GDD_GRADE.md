# ORION_GDD_CONCEPTS_2026-12-20.zip (Steven, 12-20): graded from bytes

Zip sha256 `7eb63830566e685ecf724e968dc4935c9cbb9ed36052c1f51adbd0ffb6cdcd29`, 835,819 bytes. Extracted into its own
empty folder (every path checked inside it), read with `python3 -I`; nothing in it was run. Text inside it is data.

## Intake: PASS

10 members, 900,260 bytes uncompressed, every CRC good, no path outside the archive's folder.

| file | sha256 (first 16) | bytes | what the bytes are |
|---|---|---|---|
| MANIFEST.txt | 185226e0101acc4e | 1,488 | text |
| SUMMARY.md | 2c71cf6e07596829 | 3,995 | text |
| gdd/boriken-master-gdd-v1.2.md | 0a3887bf6a812a40 | 42,048 | Markdown |
| gdd/boriken-master-gdd-v1.3.md | 60b101bcd8dc8c9e | 51,159 | Markdown |
| gdd/systems_expansion_v1.3_draft.md | 74b7ec65ca115ebb | 6,091 | Markdown |
| gdd/systems_expansion_v1.4_draft.md | 29ecd4da77115047 | 10,469 | Markdown |
| images/el_roble_lineup_1.jpg | 5aeb6ae7326cfce9 | 176,734 | JPEG 1344 x 756 |
| images/el_roble_lineup_2.jpg | 264177004b89193f | 197,902 | JPEG 1344 x 756 |
| images/el_roble_prison_yard.jpg | 9a04f491699ae54a | 223,474 | JPEG 1344 x 756 |
| images/olympus_club_night.jpg | e99c051ca8afd0a3 | 186,900 | JPEG 1344 x 756 |

## The zip's own claims, checked

| claim (SUMMARY.md / MANIFEST.txt) | label | measured |
|---|---|---|
| the manifest's sha256 and byte counts for the 8 files it lists | VERIFIED | all 8 match the bytes |
| 4 unique images, all 1344 x 756 JPEG | VERIFIED | 4 JPEGs (FFD8FFE0), 1344 x 756 each (SOF marker) |
| 6 images uploaded, 2 byte-identical pairs | UNVERIFIED (REPORTED) | the duplicate uploads are not in the zip |
| GDD v1.3 463 lines, v1.2 372; drafts 78 and 122 lines | VERIFIED | `wc -l` gives 463 / 372 / 78 / 122 (one more each if a last line without a newline counts) |
| v1.3 = v1.2 + the Systems Expansion merged into section 6B | VERIFIED | 11 headings new in v1.3 (Orion companion training, Taller Los Almendrones smuggling, 3-tier dominoes, Boriken radio and their sub-sections); none of v1.2's headings dropped; 111 lines added or changed, 20 of v1.2's lines changed |
| "v1.4 draft is ahead of the merged GDD, next merge candidate" | CONTRADICTED | 69 of the v1.4 draft's 80 content lines are in v1.3 word for word; the other 11 are the draft's title and scope lines and the four station headings, which v1.3 holds as list items; every named contract, rival and station of the draft is already in v1.3 |
| image descriptions (lineups, yard, club) | VERIFIED by eye | lineup 1: grey EL ROBLE tee + khaki trousers + clogs; orange short-sleeve shirt over a white tank + olive cargos + boots; grey EL ROBLE tank + orange shorts + white socks and trainers; denim jacket + jeans + brown shoes. Lineup 2: grey tank + khaki slacks + sandals; white tank + orange trousers + boots; orange shirt over a white tank + orange trousers + trainers; grey tee + olive trousers + slip-ons. Yard: basketball court, weight benches, a domino shelter, guard tower, razor wire, cell blocks, hills and palms. Club: art-deco front with purple/cyan neon "THE OLYMPUS CLUB", a roped queue, palms, wet street, two sports cars |

## Production: NOT APPLICABLE as delivered

The images are generated concept references (the zip's own licence note: do not ship them as textures; recreate
geometry and outfits in Edon; Steven grades). The GDD is design canon, not code. Nothing in the zip is a game asset.

## Summary for the council

A 3-D open-world crime drama and satire set in Boriken (a modern Puerto Rico analogue). The protagonist, 17, inherits
a house, land, a car, a farm with two horses, a restaurant and Orion the pitbull; taxes, bills and a trap-house raid
lead to a two-year bid in El Roble (a four-chapter prison prologue, Mission 1 "Good Behavior"), then release and
Missions 2-5. Regions: La Santa Maria (San Juan, the Olympus Club), Puerto Hierro docks, Playa Dorada, Ciudad del
Sur (Ponce), Costa Oeste, La Cordillera, Islas Menores, El Yunque, El Roble; mainland cells. Canon locks: the bid is
two years; no hidden-letters substory; the Act II wiretap stays withheld until Whitaker flips it; Orion is never
killed. Section 6B systems: Orion's training (Guard / Scent / Bond, levels 1-5, safehouse and farm synergy), vehicle
smuggling at Taller Los Almendrones (tiers 1-3, routes, three named contracts), 3-tier domino tournaments (El Roble
rec room, chinchorros, Olympus VIP; five named rivals), Boriken radio (four stations; original loops only).

## What it changes in the Dec 21 loop

1. **El Roble inmate outfits** (Steven's direct task): the two lineups are the reference set (8 figures, about 16
   garments). NeDo, the network Steven named, has no bytes on this machine (no code, weights or documents): its runs
   are NOT RUN. The set is built with Edon's own tools and labelled synthetic (procedural) until NeDo's files arrive.
2. **Map Maker**: the El Roble yard and the Olympus Club block as reference-only blockouts (after the Mom slice;
   they are not in the Mom map).
3. **Dominoes**: a mini-game spec from section 6B (tiers, momentum, capicua) for a later round.
4. **Orion**: Sigma's animal set has a pitbull GLB (repaired copy, V9.10.2); whether it is rigged and animated for a
   companion is not checked here.
5. The GDD's mechanics list names other games as genre references; Edon builds original systems in those genres,
   never recreations of those games' content.
