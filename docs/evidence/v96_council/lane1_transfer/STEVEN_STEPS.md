# Getting EDON_V9_5_GAME_BUILDS_4300.zip onto Sigma's disk (Lane 1)

The zip with the 76 game GLBs was delivered on 2026-12-12 as a file card in the Claude app session
"Edon 3-D runner and packager setup". It never reached Sigma's sandbox. Sigma can only read files that are
uploaded into Sigma's own chat, and they land in `/mnt/user-data/uploads`. The zip is 121.6 MB, so
`edon_transfer.py` first checks it and splits it into parts small enough to upload. Sigma then rebuilds and verifies
the 76 GLBs, byte for byte, against the delivery record.

What the delivery record says (from the delivery session's events and `docs/evidence/v95_new_characters/`):

| | value |
|---|---|
| zip | `EDON_V9_5_GAME_BUILDS_4300.zip`, 121,629,886 bytes |
| zip SHA-256 | `b2a282e730a326664b249989318d22204e808e09c49763b8a0705aa58ab0c913` |
| manifest | `MANIFEST.csv` 22,574 bytes, SHA-256 `8150fd7e...` = `delivery_manifest.csv` in this repo (byte-identical) |
| GLBs | 76 game builds, 65 joints, 43 clips, 3,000-4,300 triangles each (from the manifest) |

## Steps (about 10 minutes)

1. **Download the zip.** In the Claude app, open the session "Edon 3-D runner and packager setup" and scroll to
   12-12. Tap the file card `EDON_V9_5_GAME_BUILDS_4300.zip` and save it. It goes to `Download`.
2. **Put `edon_transfer.py` in `Download` too.** It is in this delivery and in the repo at `edon_studio/edon_transfer.py`.
3. **Run it in Pydroid 3.** Open `edon_transfer.py` and press Run with no arguments (allow storage access if asked).
   It finds the zip and checks its size, its SHA-256 and every member's CRC. Then it writes a folder
   `Download/EDON_V9_5_GAME_BUILDS_4300_TRANSFER/` with about 6 part zips (each under 24 MiB), `TRANSFER.json` and
   a copy of `edon_transfer.py`.
   - If it prints `STOP: ... Download it again`, the download is damaged. Download it again and re-run.
4. **Upload all of that folder to Sigma in one message:** the part zips, `TRANSFER.json` and `edon_transfer.py`.
5. **Ask Sigma to run this one command** (also printed at the end of step 3):
   ```
   python3 -I /mnt/user-data/uploads/edon_transfer.py verify /mnt/user-data/uploads --extract /home/claude/edon_v95_game --report /home/claude/edon_v95_game/verify.json
   ```
   Success is the line `VERIFY PASS: 76 of 76 GLBs match the delivery manifest (sha256, bytes, triangles, joints, clips)`.
   Anything else names the part or GLB that failed. Re-upload only those parts.

If the chat refuses a `.py` upload, rename the script to `edon_transfer.txt` and run `python3 -I .../edon_transfer.txt verify ...`
(Python runs any file name). If the chat accepts the 121.6 MB zip whole, upload the zip and the script instead:
`verify` accepts the original zip too.

Do not put the GLBs in the GitHub repo. It is public, and several designs still carry GTA_SA names (Council rule:
rename before ship).

## What was checked here

- `tests/test_transfer_v95.py`: 12 tests. Before the module existed the file failed to collect
  (`pytest_before_module.txt`). With it, 12 passed (`pytest_transfer.txt`). They cover a split and rebuild that is
  byte-identical, the original zip accepted, a changed part named, missing parts listed, a damaged download
  refused, unsafe member paths never used, and exit codes 0 and 3.
- A full-scale dry run used 76 synthetic members at the delivered byte sizes (`fullscale_parts.json`). It packed in
  4.2 s into 6 parts of 22.09/21.99/22.31/22.17/22.10/4.46 MiB.
- **Not run:** the real zip. Its bytes are not on this machine, and they are not on Sigma's either until step 4.
  "Verified" for Lane 1 means Sigma's `VERIFY PASS: 76 of 76`, and nothing before it.
