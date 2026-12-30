> **How far to trust this.** Written by the facade worker of loop 4 before the cities were built, and kept as it was handed in.
> It had web search only: no page was opened and no photograph was seen. Every "fact" is what a search result quoted; colours,
> shares and opening sizes are the worker's judgement. The scripts it names (`l4/fw/...`) are not in the repository.
> What was built from it, and what was decided otherwise, is in `README.md` and at the end of `CRITERIA.md`.

# Facades and building scale: audit and references (loop 4, facade worker)

Part 1 is measured from `w3/project/data/*_scan.json`, `exterior_v2.gd`, `main.gd` and `facade_atlas.png` (scripts and raw
numbers: `l4/fw/audit.py`, `heights.py`, `heights2.py`, `levels.py`, `bays.py`, `block.py`, `scale.json`, `heights.json`, `fronts.json`).
"Local metres" are the game's metres: scan units × 2.5 in plan (a quarter of real size), scan heights × 0.55. The hero is 1.80 m.

## In short: doubts first

1. I read no source page and saw no photograph: this session's network blocks them. Facts are what the web search quoted from the linked pages.
2. I found no outside colour for eleven of Mayagüez's twelve named buildings (only Teatro Yagüez: yellow and white), and not a word on the facades of
   Casita Rosa, Farmacia La Candelaria, La Palma, Darlington, Cesaní and the market. What is drawn there is judgement.
3. All colour numbers, all shares of the kinds and all real opening sizes are my judgement.
4. Two criteria pull against each other where heights are real: 560 buildings, one storey by their height, have walls under 2.2 m after × 0.55 (A2 against A4).
5. In Old San Juan the scan's true datum is the number of levels (865 of the first 877 heights are exact multiples of 3.1 m; the 11-storey bank is
   11 × 3.1). Metres × 0.55 with 2.75 m storeys turns that city from 21% one-storey houses into 66%, and its balconies go. Keep the levels, not the metres.
6. One kind makes up about three quarters of Old San Juan (judgement; 88% of its buildings touch a neighbour): criterion A5's "no kind over half" is not true to it.
7. Mayagüez and Ponce heights are placeholders (all but two each): documented storeys may replace them. Hotel Colonial and La Palma have two or more.
8. The city hall of 1926, opposite the Catedral, is missing from the scan. The block in CRITERIA.md has nine buildings in the scan, not ten.
9. The most useful corrections (louvred leaves that fill the opening instead of side shutters, an arched opening, clay tile only where a source has it) are in the version of 11:21.
   Open: the arch as a window does not fit the narrow bays of masonry houses and can leave a wall blank (2e, no. 5); paler masonry houses; USPS with one-storey wings.
10. Half of all street fronts are narrower than one 2.4 m tile (58% in Ponce), and 29 to 70% of the street walls have less than 0.6 m free before them. Six fronts of ten hold only one
    full-size opening a storey.

## Part 1. The scale audit

### 1.1 Doors and storeys (exterior v2, the same in all four cities)

| What | Drawn | Against the hero |
|---|---|---|
| Door leaf | 0.35 × 0.55 m (`DOOR_W`, `DOOR_H`; never less: the lowest wall is 1.65 m and the cap is 0.8 × the wall) | 19% of the hero's height wide, 31% high: knee height |
| Facade cell | 6.0 × 6.0 m (`CELL` 2.4 × `TILE_SCALE` 2.5) | |
| Storey, cells 0–5 (60% of the buildings: cell = building number mod 10) | ground floor 1.54 m, upper floors 1.47 m; four in a cell | 0.82–0.86 of the hero |
| Storey, cells 6–9 (40%) | 1.88 m; three in a cell | 1.04 of the hero |
| Window bay | 1.4–1.5 m, four in a cell | |
| Wall top cut | 3.41 / 5.12 / 6.82 m (6.2 / 9.3 / 12.4 × 0.55) fall inside a storey: 6.82 m is over one cell, so a shop front starts again under the roof | |

So the lead's "1.5 m storeys" holds for six cells of ten; four of ten have 1.88 m.

### 1.2 Which heights are real

| City | Buildings | 6.2 / 9.3 / 12.4 | Shares of the three | Same height as the 6 nearest: found / shuffled | Moran's I (6 nearest), z, p against 999 shuffles | Verdict |
|---|---|---|---|---|---|---|
| Mayagüez | 2,101 | 2,099 | 25.0 / 49.4 / 25.6% (1:2:1 fits, p 0.78) | 37.5 / 37.2%, p 0.50 | 0.006, z 0.5, p 0.58 | placeholders: a draw from {6.2, 9.3, 9.3, 12.4}. No link with footprint area (Spearman −0.013, p 0.56). Real: Condominio Torre Peral 24.8 m (8 levels), Edificio Darlington 44.8 m |
| Ponce | 2,352 | 2,350 | 25.5 / 49.8 / 24.7% (p 0.85) | 37.3 / 37.4%, p 0.88 | 0.001, z 0.1, p 0.94 | placeholders (area: −0.021, p 0.30). Real: no. 863 (18.6 m), Bakery Cash and Carry (3.1 m) |
| Viejo San Juan | 1,232 | 1,004 | 47.5 / 37.0 / 15.5% (1:2:1 refused, p 4e-60) | 47.1 / 38.6%, p 0.001 | all 1,232: 0.281, z 18.4, p 0.001 | nos. 1–877: mostly real level counts × 3.1 (I found 3.1 m only here; 101–877 have 351/161/58, clustered). Nos. 878–1232 (355): placeholders again (87/181/80, 1:2:1 fits p 0.66, no clustering: z −1.7 to 0.5 in windows of 100) but for seven odd values |
| Santurce | 1,805 | 458 | 41.5 / 40.2 / 18.3% (1:2:1 refused, p 3e-15) | 39.4 / 36.5%, p 0.02 | the other 1,347: 0.294, z 19.9, p 0.001; the three alone 0.043, z 1.8, p 0.07 | 1,255 heights are measured ones (129 different values, follow footprint area: Spearman 0.54); nos. 401–1600 are 96% such. The 458 "round" ones sit in nos. 1–400 and 1601–1805, do not follow area (0.05, p 0.28): at most 336 of them can come from the 1:2:1 draw, the rest are level counts |

What a real height is: in Viejo San Juan it is a count of levels × 3.1 m, not a survey. In Santurce it is mostly a height in metres.

Two checks of that. Banco Popular in Old San Juan stands at 34.1 m in the scan = 11 × 3.1, and [a source](https://www.jaimemontilla.com/other-architects)
of its own gives the building eleven storeys; so does the archive of the university's school of architecture (Archimages, entry [391](https://www.archimages.uprrp.edu/items/show/391) or
[393](https://mail.archimages.uprrp.edu/items/show/393): the search did not say which), which quotes the bank's newsroom. And of nos. 1–877 there, 865 are exact multiples of 3.1 m. One doubt stays: nos. 1–100 alone show no
clustering (z 0.5), so for them the test does not decide.

Storeys the real heights give: Old San Juan (nos. 1–877) one 21%, two 45%, three 22%, four 9%, more 3%. Santurce (nos. 401–1600, by metres: under 4.6, 7.7,
10.8, 17) one 38%, two 42%, three 13%, four or five 5%, more 1%.

### 1.3 Real low walls that cannot hold a door (criteria A2 and A4 collide)

Heights × 0.55 under 2.2 m: Viejo San Juan 185 buildings (184 at 1.71 m, one storey), Santurce 374 (173 under the hero's
1.80 m), Ponce 1, Mayagüez 0. Under 2.7 m (one tile): VSJ 185, Santurce 591, Ponce 1. A true one-storey house of 3.1 m gets a wall
of 1.71 m. "Every storey at least 2.2 m" and "real heights are kept" cannot both hold there: 560 buildings need a stated exception.

The same squeeze hits storeys. With the generator's rule of the hour (`H = max(h × 0.55, 2.75)`; storeys = `round(H / 2.75)`, at most `H / 2.25`), Old San Juan's 865 level counts become:

| Storeys | 1 | 2 | 3 | 4 | 5 or more | mean |
|---|---|---|---|---|---|---|
| In the scan | 184 (21%) | 390 (45%) | 190 (22%) | 76 (9%) | 25 (3%) | 2.3 |
| Drawn | 574 (66%) | 266 (31%) | 11 | 8 | 6 | 1.4 |

A two-storey house with a balcony over the street, the city's picture, would be drawn with one storey and no balcony. Proposal: where the scan's height is a
level count, keep the count and let the typology set the metres (levels × 2.7), and say so as a change to A4. For Santurce the metres are real: there the
squeeze has to be stated.

### 1.4 Street fronts, party walls, free width

A wall "faces a street" when a line straight out of it meets the middle of a street (not footways, service roads, motorways)
within 8 m and before any other building. A front is all such walls of one building within 25° of one direction; the figure is
the one nearest its street. "Touching": 0.10 m or less (0.4 m real) over at least 0.4 m of wall.

| | Mayagüez | Ponce | Viejo San Juan | Santurce |
|---|---|---|---|---|
| Buildings with a street front | 1,899 of 2,101 | 2,130 of 2,352 | 1,050 of 1,232 | 1,523 of 1,805 |
| on two or more streets (corner) | 691 | 730 | 270 | 484 |
| Front width: 10 / 25 / 50 / 75 / 90% (m) | 1.47 / 1.77 / 2.32 / 3.31 / 5.13 | 1.39 / 1.69 / 2.18 / 3.20 / 4.97 | 1.47 / 1.88 / 2.38 / 3.35 / 5.28 | 1.49 / 1.91 / 2.52 / 3.52 / 5.59 |
| the same, real size (median) | 9.3 m | 8.7 m | 9.5 m | 10.1 m |
| Fronts narrower than one 2.4 m tile | 53% | 58% | 51% | 45% |
| narrower than 1.8 m / 1.2 m | 27% / 3.5% | 31% / 4.1% | 21% / 4.2% | 20% / 4.0% |
| Wall length within 0.10 / 0.25 / 0.50 m of a neighbour | 3.9 / 9.1 / 18.4% | 3.4 / 7.6 / 16.4% | 46.9 / 47.9 / 49.8% | 9.6 / 13.4 / 20.9% |
| Buildings touching nobody | 1,781 (85%) | 2,065 (88%) | 153 (12%) | 1,118 (62%) |
| in pairs / rows of 3–5 / rows of 6 or more | 164 / 127 / 29 | 158 / 93 / 36 | 54 / 115 / 910 (longest 37) | 274 / 328 / 85 |
| Gap to the nearest wall of those: 25 / 50 / 75% (m) | 0.23 / 0.39 / 0.69 | 0.25 / 0.45 / 0.79 | 0.26 / 0.91 / 1.91 | 0.19 / 0.36 / 0.69 |
| Free width from a street wall to the street's ribbon: 10 / 25 / 50 / 75% (m) | −0.03 / 0.29 / 0.74 / 1.76 | −0.23 / 0.17 / 0.67 / 1.61 | −0.20 / 0.01 / 0.27 / 0.84 | 0.14 / 0.51 / 1.00 / 2.04 |
| Street wall with under 0.6 m free / the ribbon runs into the wall | 42% / 11% | 47% / 18% | 70% / 24% | 29% / 7% |
| Wall to wall across the street: 25 / 50 / 75% (m) | 2.59 / 3.45 / 6.15 | 2.67 / 3.59 / 6.62 | 1.74 / 2.09 / 3.90 | 3.12 / 4.66 / 6.97 |

How many openings a front holds, from the same widths:

| Share of street fronts that hold | Mayagüez | Ponce | Viejo San Juan | Santurce |
|---|---|---|---|---|
| two openings of 1.14 m (`puerta_alta` with its frame), 0.15 at the edges, 0.20 between | 36% | 32% | 35% | 40% |
| two openings of 0.96 m (0.86 m clear), 0.12 and 0.12 | 51% | 46% | 55% | 59% |
| Corner houses with a cut-off corner of 0.35–2.2 m | 27 of 566 (5%), median 0.73 m | 75 of 612 (12%), 1.02 m | 11 of 225 (5%), 0.73 m | 32 of 402 (8%), 0.81 m |

What follows from it (my judgement): the narrow gaps of 0.2–0.5 m in Mayagüez and Ponce are 1–2 m side yards at a quarter of
their size; nobody will walk or look into most of them. Treat a wall with less than about 0.6 m in front of it as blind.
Only Viejo San Juan is a city of rows.


### 1.5 The representative block

| No. | Name | Scan's placeholder × 0.55 | Size (m) | Fronts |
|---|---|---|---|---|
| 390 | none | 6.82 | 2.1 × 4.9 | north 1.98 |
| 391 | Yatai | 3.41 | 1.8 × 5.0 | north 1.83 |
| 392 | Farmacia La Candelaria | 3.41 | 2.1 × 5.0 | north 1.98 |
| 1033 | Western Ballet Theater of PR | 5.12 | 4.6 × 13.8 | west 11.35, north 3.69, south 2.93; two cut-off corners, 1.45 and 1.30 |
| 1034 | none | 5.12 | 1.6 × 3.5 | south 1.53 |
| 1035 | Casita Rosa | 6.82 | 2.1 × 3.5 | south 2.10 |
| 1036 | Atelier Dally Núñez Fashion Designer | 3.41 | 1.8 × 3.2 | south 1.73 |
| 1037 | Hotel Colonial | 3.41 | 7.4 × 8.9 | east 8.68, south 3.83 |
| 1038 | Bartopia Gastrobar | 5.12 | 2.9 × 5.1 | east 5.13, north 2.93 |

These are all the footprints that touch the box x −4304 to −4289, z 150 to 165: nine, two of them without a name. CRITERIA.md says ten, three without a name; the nearest
other building (no. 2083) ends 1.6 m outside the box.
Six of the nine have a single front of 2.1 m or less: one opening a storey (two of the narrow size need 2.28 m).

## Part 2. References

How far to trust this part: this session's network does not let me open the pages (`en.wikipedia.org`, `npgallery.nps.gov`
and the rest answer "host not found"; they would have to be allowed in the environment's network settings). I had the web
search only: every fact below is what the search quoted from the linked page, not my own reading of the whole page, and I saw
no photograph. "None found" means I looked and nothing turned up. "(judgement)" is mine. Pictures were not downloaded.

### 2a. The kinds of building

The ids are the names of your own kinds where one fits; `sanjuanera` is new. "Real" is the opening's real size, "game" what fits a 2.7 m storey: width × height with
the frame. Shares are percent of all buildings in each scan, and of the ones round Plaza Colón: my judgement, each ± 10 points.

| Kind | Storeys | Roof | Walls | Openings (real / game, m: judgement) | Balcony, porch | Cornice, awning | Setback | Mayagüez / its centre / Ponce / VSJ / Santurce | Sources |
|---|---|---|---|---|---|---|---|---|---|
| **Casa criolla de mampostería** `criollo` | 1–2 | flat behind a parapet; zinc on wooden beams behind the cornice | brick, stone or rubble, plastered, on a raised base; pinks, peaches, limes; white trim (judgement) | a row of equal tall double doors, floor to transom, wooden leaves of movable louvres or panels, coloured glass or a fan light above; the windows as tall as the doors (judgement) (1.2 × 3 / 0.96 × 2.4) | porch or balcony along the front: slim columns (wood, Ionic or Corinthian), iron rails | one continuous cornice, pilasters between the openings, a parapet; awning: none (judgement) | none (judgement); joined to its neighbours in the oldest, the porch a few steps up | 12 / 20 / 22 / 0 / 4 | [Ponce Creole](https://en.wikipedia.org/wiki/Ponce_Creole), [Wiechers-Villaronga house](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/84003151_text), [Subirá (Frau) house](https://docs.pr.gov/files/OECH/Lugares%20Historicos/Propiedades%20en%20el%20Registro%20Nacional/Ponce/Residencia%20Subir%C3%A1.pdf), [Heygler house](https://npgallery.nps.gov/GetAsset/be667b3a-e9ee-4f2a-bb2d-7da0f2ca75f0), [De Diego house](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/86000624_text) |
| **Casa sanjuanera, in rows** `sanjuanera` | 1–4 | flat azotea with a parapet; low clay tile on the oldest one-storey houses only | thick lime masonry, plastered; pastels side by side | ground floor: one big door to the passage and tall doors; upper floors: two to four tall double doors onto the balcony (all judgement) (1.2 × 3 / 0.96 × 2.4) | wooden balconies on beams that come out of the wall, posts and turned balusters, some with a small roof (judgement); others of wrought iron | a cornice over the top floor that keeps rain off the wall, then the parapet; awning: canvas over some shops (judgement) | none; party walls on both sides (47% of all wall length in the scan), the yard inside | 0 / 0 / 0 / 76 / 0 | [wooden balconies of Old San Juan (Gil Crespo)](https://mdc.ulpgc.es/files/original/838cdfb578259b8dca85d9f01c99ee0efe5eb4f9.pdf), [azotea roofs (Ortiz Colom)](https://heritageandsociety.blogspot.com/2005), [Old San Juan architecture](https://www.wyndhamriomar.com/art-vignettes/old-san-juan-historic-architecture), [Old San Juan, NPS](https://www.nps.gov/nr/travel/American_Latino_Heritage/Old_San_Juan.html) |
| **Casa de madera y zinc** `madera` | 1 | zinc gable, sloping to the sides or the back, never to the street; zinc hip | painted boards on a wooden frame, raised on short piers | a door between two windows, all with double leaves of louvres or boards, no glass (judgement) (0.95 × 2.2 / 0.9 × 2.1) | along the whole front, or an L round the corner; wooden posts, turned balusters (judgement) | open eave with a board under it (judgement); awning: none | rows without front yards in the old port quarter; elsewhere a small yard | 18 / 8 / 17 / 1 / 12 | [Playa de Ponce](https://docs.pr.gov/files/OECH/Lugares%20Historicos/Propiedades%20en%20el%20Registro%20Nacional/1%20Nominaciones%20tematicas/MC100008103%20Desarrollo%20del%20barrio%20de%20la%20Playa%20de%20Ponce.pdf), [Ramírez Fuentes house](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/88000965_text), [Casa Vigil](https://npgallery.nps.gov/GetAsset/7d5776f4-cbc7-4bd5-b2b2-c3f4932bd853), [Creole house](https://latinxproject.nyu.edu/intervenxions/afro-puerto-rican-women-and-the-creole-house) |
| **Casa de hormigón con marquesina** `casa` | 1–2 | flat slab, its edge out as an eave (judgement); flat behind a low parapet (judgement) | concrete block, plastered; mostly white, cream and light grey (judgement) | wide aluminium jalousies behind ironwork; the door behind an iron gate (judgement) (1.5 × 1.1 / 1.2 × 1.2) | a roofed terrace with a low wall of pierced blocks or curved ironwork | none: the slab's edge; awning: aluminium over some windows (judgement) | 3 to 5 m of yard (judgement); the car port left or right of the door, of the same block and slab | 38 / 17 / 32 / 2 / 40 | [carport study](https://journals.lib.unb.ca/index.php/MCR/article/download/31882/1882528031?inline=1), [carport thesis](https://scholarworks.iu.edu/dspace/items/8e7e1916-dcc6-48b6-8a09-a64d9a8381c1) |
| **Comercio con vivienda encima; esquina en chaflán** `comercio` | 1–3 | flat behind a parapet; flat behind a stepped parapet (judgement) | plastered masonry or concrete, the ground floor often another colour (judgement) | ground floor: two to four wide openings with roll-up shutters or glass, a sign band over them; upper floors: a row of equal windows or balcony doors (all judgement) (2.4 × 2.8 / 2.2 × 2.2) | shallow, on the upper floor; on a corner it runs round the cut | continuous cornice and parapet; awning: a flat concrete canopy or canvas over the pavement (judgement) | none | 16 / 36 / 15 / 8 / 17 | [La Bolsa](https://www.jaimemontilla.com/other-architects), [Ponce Historic Zone](https://en.wikipedia.org/wiki/Ponce_Historic_Zone), [Casino de Ponce](https://en.wikipedia.org/wiki/Antiguo_Casino_de_Ponce), [Edificio del Valle](https://www.wikipedia.org/wiki/Edificio_del_Valle) |
| **Art déco y streamline** `deco` | 2–3 | flat behind a stepped or rounded parapet (judgement) | smooth plaster on concrete; blue, beige and pink on the best known | wide windows, glass brick, wooden louvres later changed for aluminium (1.8 × 1.2 / 2.4 × 1.2) | jutting out; horizontal rails (judgement) | none; stepped, fluted pilasters at the entrance, one with a round stair tower; fins (judgement); awning: concrete awnings on brackets over windows, clad in clay tiles on the Figueroa Apartments; plain thin brows elsewhere (judgement) | none to 2 m (judgement) | 5 / 10 / 4 / 3 / 8 | [Figueroa Apartments](https://npgallery.nps.gov/GetAsset/8d2aba50-b26a-41e2-bfc6-3d3e45a9c94d), [Edificio Aboy](https://en.wikipedia.org/wiki/Edificio_Aboy), [Miami Building](https://en.wikipedia.org/wiki/Miami_Building), [Falansterio](https://docs.pr.gov/files/OECH/Lugares%20Historicos/Propiedades%20en%20el%20Registro%20Nacional/San%20Juan/El%20Falansterio%20de%20Puerta%20de%20Tierra.pdf) |
| **Apartamentos walk-up (the tall ones: torre)** `apartamentos` | 2–5 | flat, stair house and tanks on it (judgement) | concrete, off-white (judgement) | the same bay on every floor: jalousies, or sliding glass on a balcony (judgement); passages and stairs behind screens of pierced block (2 × 2.1 / 1.7 × 2.3) | one a flat: a slab with an iron or block rail | none: the slabs show as lines; awning: none | 2 to 4 m, cars under or before it (judgement) | 6 / 4 / 5 / 4 / 14 | [Edificio del Valle](https://www.wikipedia.org/wiki/Edificio_del_Valle), [architecture of the 1960s](https://docs.pr.gov/files/OECH/Lugares%20Historicos/Propiedades%20en%20el%20Registro%20Nacional/1%20Nominaciones%20tematicas/MC100004235%20Arquitectura%20de%20la%20d%C3%A9cada%20de%20los%201960%20en%20Puerto%20Rico.pdf), [Miami Building](https://en.wikipedia.org/wiki/Miami_Building) |
| **Cívico y religioso, neoclásico** `civico` | 1–2 | flat behind a balustrade; dome or vault on a few | plaster on masonry or concrete: white, cream, yellow | tall arched or straight double doors between columns two storeys high; the three middle bays stand out as a portico (1.5 × 3.5 / 1.1 × 2.4) | one over the entrance, stone balusters | a heavy cornice with dentils, a pediment or a balustrade; awning: none | on steps, free on three or four sides | 2 / 3 / 2 / 5 / 2 | [city hall of Mayagüez](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/85003046_text), [Casino de Ponce](https://en.wikipedia.org/wiki/Antiguo_Casino_de_Ponce), [city hall of Ponce](https://en.wikipedia.org/wiki/Ponce_City_Hall) |
| **Mercado, almacén y nave** `nave` | 1 | low zinc gable; flat | brick masonry (the old warehouses) or concrete block | wide doors with roll-up shutters, a high band of pierced block (judgement) (3.5 × 3.5 / 2.2 × 2.3) | none | a front wall that hides the gable (judgement); awning: a canopy on the loading side (judgement) | its own plot, cars round it | 3 / 2 / 3 / 1 / 3 | [Playa de Ponce](https://docs.pr.gov/files/OECH/Lugares%20Historicos/Propiedades%20en%20el%20Registro%20Nacional/1%20Nominaciones%20tematicas/MC100008103%20Desarrollo%20del%20barrio%20de%20la%20Playa%20de%20Ponce.pdf), [market of Ponce](https://en.wikipedia.org/wiki/Plaza_del_Mercado_de_Ponce) |

### 2b. The named buildings of Mayagüez

Front: the direction the main wall looks, x east, z south (so [0, −1] is north), from the plan's own wall. Heights: only
Torre Peral (24.8 m) and Darlington (44.8 m) are real in the scan; every other one here is a placeholder, so a documented
number of storeys may replace it.

| Building (no.) | Front, width, street | Storeys | What the sources say | Confidence | Source |
|---|---|---|---|---|---|
| Catedral Nuestra Señora de la Candelaria (21) | [−1, 0] west, 5.45 m, to Plaza Colón; the footway of the plaza ends at it. All four sides are free: sides 12.7 m, back 5.85 m | none found (a church: one tall nave is judgement) | East end of Plaza Colón. Two towers today (a visitor's review only); the old pair was octagonal: 1918 brought one down and the other was blown up. Today's facade: Carlos J. Ralat, finished 2004, with columns that recall Puerto Rican churches of the 19th century. The style is given three ways: Spanish Revival with Art Deco touches, neoclassical after the 1780 church, "classic Spanish". Pediment and colour: none found | front high; two towers medium; colour none found | [Wikipedia, cathedral](https://en.wikipedia.org/wiki/Cathedral_of_Mayag%C3%BCez), [barrio-pueblo](https://en.wikipedia.org/wiki/Mayag%C3%BCez_barrio-pueblo), [Discover PR](https://www.discoverpuertorico.com/profile/catedral-nuestra-senora-de-la-candelaria/8583), [list of churches](https://en.wikipedia.org/wiki/List_of_churches_in_the_Diocese_of_Mayag%C3%BCez) |
| Teatro Yagüez (23) | [0.06, −1] north, 5.95 m, Calle McKinley (Candelaria); the long side, 10.83 m, is on Dr. Basora; the corner between them is cut off (1.07 m) | none found | 1909, burnt 1919, rebuilt 1920, Sabàs Honoré. Yellow and white, a lavish facade of columns, a domed roof. Neo-baroque, not Art Deco. The register's pictures name a pediment and dome details; the glass dome is later | colour, columns, dome high; which side is the front medium (the short side on the main street: judgement) | [Fodor's](https://fodors.fodors.com/world/caribbean/puerto-rico/rincon-and-the-porta-del-sol/places/mayaguez/things-to-do/sights), [Wikipedia](https://en.wikipedia.org/wiki/Teatro_Yag%C3%BCez), [register form](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/85003086_text) |
| Logia Adelphia (1015) | [0, −1] north, 3.27 m, Calle Sol 64 Este | 2 | 1912, Sabàs Honoré, reinforced concrete. All the ornament is on the north facade; the side walls are plain. Colour: none found | high; colour none found | [register form](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/86000323_text), [Wikipedia](https://en.wikipedia.org/wiki/Logia_Adelphia) |
| Hotel Colonial (1037) | [1, 0] east, 8.68 m, Calle Iglesia 14 Sur; second side [0, 1] south, 3.83 m, Santiago R. Palmer | 2 (the scan's placeholder is 3.41 m: one storey) | About 1920, brick and concrete; a former convent with its chapel; "baroque facade and vaulted roof"; 29 rooms. The white the reviews speak of is indoors. Outside colour: none found | address and storeys high; look medium; colour none found | [Travel Weekly](https://www.travelweekly.com/Hotels/Mayaguez-Puerto-Rico/Hotel-Colonial-p50863893), [Oyster](https://www.oyster.com/puerto-rico/hotels/hotel-colonial-puerto-rico/) |
| Casita Rosa (1035) | [0, 1] south, 2.10 m, Santiago R. Palmer (the only street it meets) | none found | none found. Pink from its name only (judgement) | front from the plan alone; the rest none found | |
| Farmacia La Candelaria (392) | [0, −1] north, 1.98 m, 68 Este Calle Ramos Antonini | none found | A pharmacy at that address in 2024, when a health plan took it off its list for a time; whether it is open today: not known. Facade: none found | front high; the rest none found | [ASES circular 24-0111](https://docs.pr.gov/files/ASES/Comunicaciones/Cartas%20Normativas%20%26%20Circulares/CARTAS%20NORMATIVAS%20%26%20CIRCULARES%202024/Carta%20Circular%2024-0111-%20Remoci%C3%B3n%20temporera%20de%20la%20Red%20de%20Vital%20-%20Farmacia%20La%20Candelaria%20y%20cierre%20voluntario%20%E2%80%93%20One%20Stop%20Prescripti.pdf) |
| Edificio La Palma (342) | [0.98, 0.19] east, 9.8 m, Calle Peral 19–22; second side [0.19, −0.98] north, 15.55 m, José de Diego | at least 2: an office "on the second floor" is let (the scan's placeholder is 3.41 m: one storey) | "Antiguo Hotel La Palma", a historic site of the Planning Board (2006). Now offices. One listing gives 1950 as its year. Facade: none found | front medium; 2 or more storeys high; look none found | [Planning Board list 2009](https://docs.pr.gov/files/OECH/Plan%20Estatal/Ap%C3%A9ndice%20y%20Herramientas/Registro%20oficial%20de%20sitios%20y%20zonas%20historica%20JP%202009.pdf), [listing](https://www.nestseekers.com/5542940/edificio-la-palma-calle-peral-1922-secondfloor-office-space/print/) |
| Edificio Darlington (677) | none: no street within 8 m of a wall. Broad sides [0.8, 0.6] and [−0.8, −0.6]; Avenida Hostos passes 10 m to the east behind a long low building | none found. 44.8 m in the scan is 14 floors of 3.2 m (derived) | 165 Calle Méndez Vigo, a university building called historic in the 2025 call to rebuild it. Facade: none found | address high; front and look none found | [Pasquines](https://pasquines.us/?p=25026) |
| Edificio Cesaní (884) | either end: [−0.46, 0.89] on Méndez Vigo, 3.97 m, or [0.46, −0.89] on José de Diego, 3.98 m; the block is about 20 m long | none found | none found. Méndez Vigo is the main street (judgement) | front low; the rest none found | |
| USPS Miguel Ángel García Méndez (11) | [0.61, −0.79] north-east, 11.03 m, Calle McKinley, 6.2 m back from the street; the plan agrees: that side is one flat wall, the notches are all behind | 2 in the middle, 1 in the wings on both sides | 1935, Louis A. Simon. A rectangular block of two storeys with one-storey wings; tiles as ornament. Colour: none found | high; colour none found | [register form](https://npgallery.nps.gov/GetAsset/248c62bf-2306-4c69-97f7-36f451b17567), [Wikipedia](https://en.wikipedia.org/wiki/Miguel_Angel_Garc%C3%ADa_M%C3%A9ndez_Post_Office_Building) |
| Plaza de Mercado (8) | [−1, 0] west, 7.78 m, Calle Pablo Casals at Muñoz Rivera; the stepped east side, 11.67 m, is on Calle Águila; open ground on every side | none found | Address only. Facade: none found | front medium; the rest none found | [Puerto Rico Day Trips](https://www.puertoricodaytrips.com/farmers-markets) |
| Centro Cultural Baudilio Vega (22) | [0.06, −1] north, 6.69 m, Calle McKinley (its neighbours the theatre and the city hall share that street: judgement); the back, 6.76 m, is on Ramos Antonini | 2 | 1968, modern building methods, a facade ruled by arches, a theatre of 700 seats, library and museum. Colour: none found | storeys and arches medium-high; front medium; colour none found | [Wikipedia](https://en.wikipedia.org/wiki/Centro_Cultural_Baudilio_Vega_Berr%C3%ADos) |

**Missing from the scan: the city hall (Casa Consistorial, 1926).** The plot at the west end of the plaza, about x −4337 to
−4329, z 139 to 149, is empty; it faces the Catedral across the square. Two storeys of reinforced concrete, flat Corinthian
columns two storeys high, a portico in the three middle bays towards the plaza (east) and a clock tower; colour none found
([register form](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/85003046_text), [Wikipedia](https://en.wikipedia.org/wiki/Mayag%C3%BCez_City_Hall)).
Criterion A4 says "none added", so this is a gap to report, not to fill.

What the city's documented houses look like, for the unnamed ones:

- [Residencia Heygler](https://npgallery.nps.gov/GetAsset/be667b3a-e9ee-4f2a-bb2d-7da0f2ca75f0), about 1830: attached, one level, plastered masonry, on a corner, an arcaded loggia; called an excellent example of the traditional house of Mayagüez.
- [Casa Solariega de José de Diego](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/86000624_text): one storey of wood and plastered masonry on a raised base, a balcony cut into the facade, pilasters, cornice with dentils, iron railings, doors of movable louvres with coloured glass above.
- [Residencia Gómez](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/88000656_text), 1933, Méndez Vigo 60: one storey of concrete on a high base, Spanish Revival, its own yard, a carport, tiles.
- [Residencia Durán Esmoris](https://en.wikipedia.org/wiki/Duran_Esmoris_Residencia), 1921, Méndez Vigo: bungalow or Art Nouveau (the sources differ), concrete base, roof of zinc.
- [La Bolsa, E. Franco & Cía.](https://www.jaimemontilla.com/other-architects), about 1930, Méndez Vigo and Peral: three floors (the club had the upper two) mixing neoclassical, Art Deco and Moorish ornament.
- The earthquake of 11 October 1918 destroyed much of the town, so the centre is mostly plaster over concrete from the 1920s on (judgement from the dates above).
- [Residencia Ramírez Fuentes](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/88000965_text), about 1925, Méndez Vigo 117: wooden posts and boards, a hipped zinc roof with a wide overhang, an L-shaped balcony round the street corner; called typical of the upper middle class of its day.

### 2c. Named buildings in the other three cities

| City | Building | Front | Storeys | What the source says | Colour | Confidence | Source |
|---|---|---|---|---|---|---|---|
| Ponce | Parque de Bombas | [0.98, -0.21] east | 2 | wood; two two-storey towers at the front corners, open between them; horizontal bands of red and black; Gothic with Moorish touches, 1882 | 196, 38, 36 | look high; front medium-high (its other long side is the back of the cathedral: plan) | [link](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/84003150_text) |
| Ponce | Catedral de Nuestra Señora de Guadalupe | [-0.97, 0.23] west | none found | two square bell towers of three levels; double-height portico with Doric columns; a crucifix in the middle; pale blue and grey outside | 196, 218, 232 | high | [link](https://en.wikipedia.org/wiki/Ponce_Cathedral) |
| Ponce | Casa Armstrong-Poventud | [0.98, -0.19] east | none found | three bays: two wide, a narrow entrance; base of pink stone; two caryatids at the door, pilasters; faces the cathedral, 1899-1901 | none found | front and look high; wall colour none found | [link](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/87001821_text) |
| Ponce | Antiguo Casino de Ponce Gobernador Rafael Hernández Colón | [-1, -0.1] west | 2 | seven bays on Calle Marina, half-columns in the middle three; cut-off corner with a curved balcony; balustrade over the cornice; Second Empire and neo-Rococo | none found | high; colour none found | [link](https://en.wikipedia.org/wiki/Antiguo_Casino_de_Ponce) |
| Ponce | Casa Paoli | [-0.98, -0.21] west | none found | stucco front porch with an arched balcony under a woman's face; louvred doors; about 1864, rebuilt 1914 | 244, 196, 158 | look high (peach and white); storeys none found | [link](https://en.wikipedia.org/wiki/Casa_Paoli) |
| Viejo San Juan | Catedral de San Juan Bautista | [-0.98, 0.21] west | none found | whitewashed; Baroque, finished 1802; faces the small square on Calle del Cristo | 244, 241, 232 | high | [link](https://www.lonelyplanet.com/points-of-interest/catedral-de-san-juan-bautista/373325) |
| Viejo San Juan | Teatro Alejandro Tapia y Rivera | [1, 0.02] east | none found | row of arches; pilasters round small balconies; white and Naples yellow; faces Plaza Colón | 242, 210, 130 | high | [link](https://www.discoverpuertorico.com/profile/teatro-tapia) |
| Viejo San Juan | Casa Alcaldía de San Juan | [0.23, 0.97] south | 2 | arcades, towers, balconies, an inner courtyard; made to look like Madrid's city hall, 1841; faces Plaza de Armas | none found | front and look high; 2 storeys medium (a balcony hall on the second floor); colour none found | [link](https://www.fodors.com/world/caribbean/puerto-rico/san-juan/things-to-do/sights/reviews/casa-alcaldia-de-san-juan-158270) |
| Viejo San Juan | Banco Popular de Puerto Rico | [0.25, 0.97] south | 11 | Art Deco, 1939; eleven storeys: the scan's 34.1 m is 11 x 3.1; over a small square | none found | storeys and style high; front medium; colour none found | [link](https://www.jaimemontilla.com/other-architects) |
| Viejo San Juan | Castillo San Cristóbal | none | none found | a fort: walls of sandstone masonry, no house facade; sentry boxes on the corners (judgement: one is named); open parade ground | 196, 176, 140 | stone high; the colour's number is judgement | [link](https://www.nps.gov/saju/learn/historyculture/san-cristobal.htm) |
| Santurce | Museo de Arte de Puerto Rico | [-0.84, -0.55] north-west | none found | neoclassical hospital block (the west wing) and a new east wing of 2000 | none found | front high; colour and storeys none found | [link](https://www.mapr.org/en/museo/sobre-el-museo/historia) |
| Santurce | Museo de Arte Contemporáneo de Puerto Rico | [-0.8, -0.6] north-west | none found | school of 1916, Georgian; red brick; white terracotta: mouldings, dentils, cornice, round windows, garlands, keystones | 158, 78, 60 | look high; the brick's number is judgement; front medium (plan) | [link](https://npgallery.nps.gov/pdfhost/docs/NRHP/Text/87001308.pdf) |
| Santurce | Centro de Bellas Artes Luis A. Ferré | none | none found | 1981, four halls round a plaza; no street within 8 m of a wall (plan) | none found | date high; front and look none found | [link](https://en.wikipedia.org/wiki/Luis_A._Ferr%C3%A9_Performing_Arts_Center) |
| Santurce | Antiguo Teatro Paramount | [-0.61, 0.79] south-west | none found | Greek Revival front of 1922, reworked in Art Deco in the 1930s; only the front is old | none found | look medium-high; front high (Avenida Ponce de León); colour none found | [link](https://www.cinematreasures.org/theaters/3835) |
| Santurce | Plaza de Mercado | [-0.78, -0.63] north-west | none found | market hall of about 1910, roof redone in 2000 | none found | date medium; front low (the wide open side: plan); look none found | [link](https://en.wikipedia.org/wiki/La_Placita_de_Santurce) |

The number in the colour column is my sRGB for the colour the source names. Left out for want of time: Iglesia de San José, Edificio Ochoa, La Perla, the city hall of Ponce (its page serves in 2a).

### 2d. Colours (sRGB)

No source gives numbers. Where a source names the colour, the name is sourced and the number is mine. Guayama's painted houses were sampled in a
[thesis](https://repository.upenn.edu/hp_theses/164) whose palette I could not open: it would be the one real measurement.

| Wall | sRGB | Basis | Kinds |
|---|---|---|---|
| blanco cal | 244, 241, 232 | tone judged; whitewash: cathedral of San Juan | criollo, sanjuanera, madera, casa, comercio, deco, apartamentos, civico, nave |
| crema | 243, 230, 200 | judgement | criollo, sanjuanera, casa, comercio, deco, apartamentos, civico, nave |
| hueso | 236, 226, 208 | judgement | madera, casa, apartamentos, civico, nave |
| amarillo Nápoles | 242, 210, 130 | tone judged; Naples yellow: Teatro Tapia; yellow: Teatro Yagüez | criollo, sanjuanera, madera, comercio, civico |
| ocre claro | 222, 170, 78 | judgement | criollo |
| limón pálido | 247, 226, 140 | judgement | a rare accent |
| melocotón | 244, 196, 158 | tone judged; peach: Casa Paoli, Ponce | criollo, sanjuanera, casa, comercio, apartamentos |
| salmón | 235, 160, 132 | judgement | criollo, comercio |
| coral | 226, 122, 100 | judgement | sanjuanera |
| rosa viejo | 222, 160, 160 | judgement | a rare accent |
| rosa pastel | 240, 196, 200 | tone judged; pink: Ponce (American Heritage), Falansterio | criollo, sanjuanera, madera, casa, deco |
| rosa fuerte | 225, 112, 140 | judgement | a rare accent |
| terracota | 190, 100, 70 | judgement | sanjuanera |
| rojo óxido | 158, 62, 50 | judgement | a rare accent |
| celeste | 168, 204, 224 | tone judged; blue: Falansterio | criollo, sanjuanera, madera, deco |
| celeste pálido | 196, 218, 232 | tone judged; pale blue: cathedral of Ponce | casa, comercio, civico |
| azul añil | 74, 110, 160 | judgement | sanjuanera |
| turquesa | 96, 180, 178 | judgement | madera |
| menta | 176, 214, 190 | judgement | criollo, sanjuanera, madera, casa, deco |
| verde agua | 140, 190, 170 | judgement | madera |
| lima | 206, 218, 150 | tone judged; lime: Ponce (American Heritage) | criollo |
| lila | 196, 178, 214 | judgement | a rare accent |
| gris cálido | 186, 184, 176 | judgement | casa, comercio, apartamentos, nave |
| arena | 214, 194, 160 | tone judged; beige: Falansterio | casa, deco, apartamentos |

| Trim, shutters, iron | sRGB | Basis |
|---|---|---|
| blanco | 246, 244, 238 | tone judged; white trim: Teatro Yagüez, MAC Santurce |
| crema | 240, 230, 206 | judgement |
| caoba barnizada | 104, 58, 36 | judgement |
| verde botella | 30, 84, 62 | judgement |
| verde oscuro | 24, 58, 48 | judgement |
| azul | 34, 78, 130 | judgement |
| vino | 120, 36, 40 | judgement |
| marrón | 78, 52, 40 | judgement |
| negro hierro | 34, 34, 36 | tone judged; wrought iron: Ponce, San Juan |
| aluminio | 190, 194, 194 | tone judged; aluminium louvres: Falansterio |
| turquesa oscuro | 28, 120, 122 | judgement |
| ocre tostado | 176, 120, 50 | judgement |

How often (judgement): in the centre 45% whites, creams and greys, 25% warm pastels, 20% cool pastels, at most 10% strong colours; on the concrete houses 60% whites and creams.

### 2e. Corrections to the tiles and proportions, in order of value

The version reviewed: `island_casas.py` saved 11:21:22 UTC (sha256 c8c9ad3e53fb) and `island_casas_tiles.py` saved 11:20:13 (1ce800cbbb12), copies in `l4/fw/read/`. I read them, ran only the functions `bays` and `fit`
over my measured fronts, and drew twelve tiles into my own folder to look at them (`l4/fw/tilecheck/tiles_1120.png`). I did not run the generator. Sizes are for a storey of 2.7 m; `storey()` stretches a tile by up to 13% on a taller one.

**Taken in while I was writing, checked in that version:**

1. Louvred leaves that fill the opening, not shutters beside a paned window (the North American shutter). The documented houses have double leaves of movable louvres in the opening itself, with coloured glass or a fan light
   above ([Wiechers-Villaronga](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/84003151_text), [De Diego, Mayagüez](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/86000624_text), [Subirá](https://docs.pr.gov/files/OECH/Lugares%20Historicos/Propiedades%20en%20el%20Registro%20Nacional/Ponce/Residencia%20Subir%C3%A1.pdf)).
   `postigos` is now 0.94 × 1.43 m with two leaves of 0.39 m; `tablas_ventana` 0.94 × 1.29 m, boards, no glass (that one is judgement). `WINDOW` and `SALE` fit the new pictures.
2. An arched opening, `arco`: 0.94 m clear, crown at 2.43 m, on the Catedral, the Centro Cultural, the civic buildings and a quarter of the masonry houses. Arches are what the sources name most: the Centro Cultural's facade, the Heygler
   house's loggia, the Subirá house's three doors, Teatro Tapia, San Juan's city hall.
3. Clay tile only where a source has it: Spanish Revival houses of the 1920s to 1940s ([Gómez, Mayagüez](https://npgallery.nps.gov/NRHP/GetAsset/NRHP/88000656_text)) and San Juan's oldest one-storey houses. `criollo` 1.2 → 0.3; the Catedral's nave and tower
   caps are plain now (I found nothing on its roof).
4. `rejas` over jalousies (judgement) and no longer on the masonry houses. Casita Rosa with one storey (judgement).

**Open, in order of value:**

5. **The arch as a window needs wider bays than the pitch gives.** `fit` lets `arco` stand in a bay of 1.256 m or more; masonry houses have bays from about 1.0 m. As if every house were such a one, on 17 to 19% of my fronts the window has no bay that takes it:
   the storey stays blank unless a balcony brings its own doors (85% are meant to have one), and on the ground floor the wall beside the door can stay blank. For `puerta_alta` (1.129 m) it is 2.3 to 3.3%, on fronts of 2.19 to 2.46 m and just under 4 m.
   The fallback to one wide bay covers only the door. Fix: one bay fewer while the window does not fit, or `postigos` (0.59 m) in its place. These shares are by rule, not counted in your output: count the blank storeys there.
6. **Old San Juan keeps its levels** (section 1.3): the rule `round(H / 2.75)` still stands. `torneado`, the turned wooden rail ([Gil Crespo](https://mdc.ulpgc.es/files/original/838cdfb578259b8dca85d9f01c99ee0efe5eb4f9.pdf)), is drawn and not used yet: for that city only, in Ponce iron is right.
7. **Paler masonry houses.** The new list has 5 pale entries of 24 (21%) and 5 strong ones (21%: turquesa, coral, mostaza, terracota, azul); before it was 1 and 6 of 15. My guess for the centre is 45% pale and at most 10% strong. Judgement against judgement: look at the
   picture, and add pales if the street looks like a toy town. `p_violeta`: I found nothing for it; leave it to the one shop.
8. **USPS**: two storeys only in the middle, the wings one storey (source in 2b); now it has two all over.
9. **Cut-off corners in Ponce** ([source](https://en.wikipedia.org/wiki/Ponce_Historic_Zone)): the plan has them on 75 of 612 corner houses. Half of them are under 1.02 m wide: too narrow for a door bay; a name board or a plain cut suits them.
10. **Small.** `zinc` has its rust in scattered specks: streaks down from the laps would be truer (judgement). `losa`, the patterned cement floor, I did not look up. A front under 1.33 m holds no `puerta_alta`: 5.5 / 7.4 / 6.2 / 5.6% of all fronts
   (Mayagüez / Ponce / Viejo San Juan / Santurce), so those houses have no door on the street unless another kind of door fits.

**A2, measured from the tiles:** the leaves are 2.07 (`puerta_alta`), 2.06 (`puerta`, `tablas_puerta`), 2.16 (`puerta_vidrio`, `puerta_reja`) and 1.96 m high (`arco`: 2.0 m or more only where the storey is over 2.75 m, as on every civic ground floor in Mayagüez), and
`fit` now keeps every door at 0.86 m or wider. `c.doors` records the opening with its light, not the leaf (2.39 m for `puerta_alta`): say which one the report gives.

Right as it is: bays from 1.12 m; equal tall openings in a row; the base band in the door's colour; the cornice on masonry; concrete brows on `deco`; white and grey flat roofs chosen from the photo; the gable to the street on deep plots, which is also the old rule in
[Playa de Ponce](https://docs.pr.gov/files/OECH/Lugares%20Historicos/Propiedades%20en%20el%20Registro%20Nacional/1%20Nominaciones%20tematicas/MC100008103%20Desarrollo%20del%20barrio%20de%20la%20Playa%20de%20Ponce.pdf) (roofs slope to the side or the back, never to the street).
