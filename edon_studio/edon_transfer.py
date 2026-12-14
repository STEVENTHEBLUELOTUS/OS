#!/usr/bin/env python3
"""Move EDON_V9_5_GAME_BUILDS_4300.zip (the 76 game GLBs of 2026-12-12) to another machine and prove it arrived.

Stdlib only, one file: runs in Pydroid 3 on Android, in a Claude.ai sandbox, or in any Python 3.8+.

ON THE PHONE (Pydroid 3): open this file and press Run, with no arguments. It finds the zip in Download, checks its
size and SHA-256 against the delivery record and every member's CRC, then repacks it into normal zips under the
upload limit, in a new folder next to it, with TRANSFER.json and a copy of this script.
    python3 edon_transfer.py check EDON_V9_5_GAME_BUILDS_4300.zip
    python3 edon_transfer.py pack  EDON_V9_5_GAME_BUILDS_4300.zip [--out DIR] [--part-mib 24]

ON THE RECEIVING SIDE (Sigma's sandbox: uploads land in /mnt/user-data/uploads):
    python3 -I edon_transfer.py verify /mnt/user-data/uploads --extract /home/claude/edon_v95_game --report verify.json
verify takes the original zip or the parts (any order, any folder), checks each part against TRANSFER.json when it
is there, then every GLB against the delivery manifest built into this file (or --manifest CSV): SHA-256, size,
the GLB header and length, and triangles, joints (65) and clips (43) read from the GLB's JSON chunk. Extraction
writes each GLB by its base name only (no paths from the archive are used). Exit 0 only when all 76 match.

Provenance of the built-in numbers: the delivery record of 2026-12-12 (zip 121,629,886 bytes, SHA-256 b2a282e7...)
and docs/evidence/v95_new_characters/delivery_manifest.csv (SHA-256 8150fd7e..., byte-identical to the MANIFEST.csv
delivered with the zip). Triangle counts follow edon_audit._count_gltf_json.
"""
import argparse
import csv
import glob
import hashlib
import json
import os
import shutil
import struct
import sys
import time
import zipfile
import zlib

TOOL = "edon_transfer 1.0 (V9.5)"
ZIP_NAME = "EDON_V9_5_GAME_BUILDS_4300.zip"
ZIP_BYTES = 121629886
ZIP_SHA256 = "b2a282e730a326664b249989318d22204e808e09c49763b8a0705aa58ab0c913"
MANIFEST_SHA256 = "8150fd7e56a2d81ab84ae8251b101ed18f8cc62e4723f74224163d4f604ca597"
EXPECTED_JOINTS = 65      # delivery_manifest.json: 65 joints on all 76 game builds
EXPECTED_CLIPS = 43       # delivery_manifest.json: 43 clips on all 76 game builds
MIB = 1024 * 1024
PART_RESERVE = 256 * 1024  # room in every part for PART_INFO.json and the zip directory
SEARCH_DIRS = ("/storage/emulated/0/Download", "/sdcard/Download", "/storage/emulated/0/Downloads",
               os.path.expanduser("~/Download"), os.path.expanduser("~/Downloads"), os.getcwd())

# (game_file, sha256, bytes, triangles) for the 76 GLBs, from delivery_manifest.csv
EXPECTED = [
    ("GTA_SA_Leo_Brown_Shirt_3D_20261206__orig__4300_UAL65_tex512.glb", "8e0e4367659196a93829f79589d67b1c4bdb603c35476f4228eaff43649acaa3", 3754252, 4300),
    ("GTA_SA_Leo_Plaid_Cargo_3D_20261206__orig__4300_UAL65_tex512.glb", "80611512f1402d5a12ca3d08d5447f1e6b014b741561040362583b4869cfefed", 3734420, 4232),
    ("2026_12_04_d910e4__orig__4300_UAL65_tex512.glb", "580f761c6d5c876d8da5f96ac3d3de9eedca9ea252d7d0f527198b3db5db8dee", 3751448, 4300),
    ("2026_12_03_158c8f__orig__4300_UAL65_tex512.glb", "db7b7d77ecf13fe3f3bb93e8c7a4de263c6fc61c9060e3f5d0ff7467733d53a7", 3907856, 4272),
    ("2026_12_04_5e87c5__orig__4300_UAL65_tex512.glb", "ec2b2fc553189538ce1df1caea55270a6e9a4af839a36448441fb106bf5138e0", 2815468, 4300),
    ("2026_12_04_9b7c07__orig__4300_UAL65_tex512.glb", "6d9fd95794419f695646b399d5bd7a45d3f46b6bc81e48e13d56e29e39b86f6b", 2828628, 4282),
    ("GTA_SA_Shirtless_Tattoo_Wicks_3D_20261206__orig__4300_UAL65_tex512.glb", "c876e46e36b6eca2ecd793fc11cf0bc2935b6d2ec1febe09a0949c2eee117d54", 3898892, 4254),
    ("2026_12_06_4a28d8__orig__4300_UAL65_tex512.glb", "a052a7e9b24345e8e3aa4693b9cb876516b2462d4afa251e22cbbf23988520c4", 4050968, 4298),
    ("2026_12_06_762cb3__orig__4300_UAL65_tex512.glb", "14ae3efee6cd3ff366630bfc72ca85fcdb75cb6353d69b874dac47d929b70616", 3891556, 4300),
    ("GTA_SA_Wicks_Chains_Male_3D_20261206__orig__4300_UAL65_tex512.glb", "6a25218a149be1d2226918e4b5083d59803f87ede011f08cee86914b6f5e749d", 3829312, 4291),
    ("GTA_SA_Boricua_Male_Dancer_3D_20261204__orig__4300_UAL65_tex512.glb", "5b05b234b1ee15b7c8a4c036615428f5dec708120835470a4bb64c34a934b2dc", 3727884, 4214),
    ("GTA_SA_Elderly_Female_3D_20261204__orig__4300_UAL65_tex512.glb", "ba0abf1eaa6f1eb67746b43473cc2f1ecdf20a2dd427e24724f3827674e93187", 3837780, 4220),
    ("GTA_SA_Female_Beige_Mini_Dress_3D_20261206__orig__4300_UAL65_tex512.glb", "8bb018b98f2a20ed3838c51eb1f5f8d1219f602d2dd4b61c407238920aca2b67", 3938716, 4222),
    ("GTA_SA_Red_Shirt_Hat_Male_3D_20261206__orig__4300_UAL65_tex512.glb", "ab9325d98eb6a2459e1df43b8d9d91453fb3af16e978dc0bc834905d2d173bf5", 3808840, 4276),
    ("GTA_SA_Elderly_Man_Guayabera_3D_20261204__orig__4300_UAL65_tex512.glb", "d9129f12015aa8d94a016c2388de894a44c92fb3b2942cb048da4c8d9c897676", 3669156, 4280),
    ("GTA_SA_Female_Bandeau_Flares_3D_20261206__orig__4300_UAL65_tex512.glb", "311ba95b10b9db6b9ae2d18a992bfca8ead1c5cf439ba54a1f7dc81665701839", 3725324, 4298),
    ("GTA_SA_White_Tee_Grey_Sweats_3D_20261206__orig__4300_UAL65_tex512.glb", "3c9fca53554dc4424f8ba81aed25b03d4d13f1eb67bfa593eeb6024d7427842e", 3728524, 4216),
    ("GTA_SA_PR_Baseball_Blue_Male_3D_20261206__orig__4300_UAL65_tex512.glb", "bf53b91c1772a0e50f9e9ee9c6996693f20b62d60ebc4f409cda565548a656bf", 3660876, 4300),
    ("GTA_SA_Blue_Outfit_Male_3D_20261206__orig__4300_UAL65_tex512.glb", "239ac9b145ebc68265eede73573592e2eb4411a70d5e0a27d18f563543be5902", 3556576, 4216),
    ("GTA_SA_Boricua_Jeans_Male_3D_20261206__orig__4300_UAL65_tex512.glb", "5a3e6e6a96cdbcb9af2b19b19689ebb445b7a846f4411747e5c7b20c248b55b3", 3706480, 4238),
    ("GTA_SA_Brown_Tracksuit_Wicks_3D_20261206__orig__4300_UAL65_tex512.glb", "64bd38e7277d2c76afce7ee06658625ca6be203b7207a5a18c986e17047580e1", 3918876, 4258),
    ("Crop_Tank_Cargo_Female_LowPoly_Meshy_AI_2026_12_04_b6a268__orig__4300_UAL65_tex512.glb", "3f2394e946a561581f369a4cba04c9caf79074c3936b6fcc7f76664dc9b3bd2f", 3173272, 4210),
    ("Dragon_Suit_Male_LowPoly_20261204__orig__4300_UAL65_tex512.glb", "94e1b21cffecc64b9659746820e34a79b2ef2e612a391db08a09960054a30ff7", 3023420, 4212),
    ("Dreadlock_Male_Black_Tee_LowPoly_20261204__orig__4300_UAL65_tex512.glb", "9b48ca7d191a958a0dc18127b14bb8de9e9345a4c618dcfd11e447f68dae183b", 3216512, 4284),
    ("Dreadlock_Male_Jeans_LowPoly_20261204__orig__4300_UAL65_tex512.glb", "a04aaf45c8764c285a8085a0096945469644bc277b89d86604637d94c7b51ba0", 3404824, 4286),
    ("Leather_Jacket_Female_LowPoly_20261204__orig__4300_UAL65_tex512.glb", "5cfd8bace3b15aa9c71fe6efe513e11288f31c75719551bea74e98d26e48f738", 3384852, 4299),
    ("Patterned_Poncho_Male_LowPoly_20261204__orig__4300_UAL65_tex512.glb", "1447a1c22554f29f1e7ce55a82c7db68686ff9bf0520e10a19ced4d830f58a43", 3239724, 4231),
    ("Spiked_Hair_Male_Cargo_LowPoly_20261204__orig__4300_UAL65_tex512.glb", "2443c2163c68be800d70ba2ce17f285b0c08948c53a167ae02cdffd6ade4355c", 3184880, 4241),
    ("Black_Tee_Cargo_Boots_Male_LowPoly_20261204__orig__4300_UAL65_tex512.glb", "db92f3a0651e2c6fe5e27361ed29b9155f162877191b6a08742e7171b2933071", 3123380, 4233),
    ("Teal_Jacket_Female_LowPoly_20261204__orig__4300_UAL65_tex512.glb", "4c70073b9bc9165cd0229cca2c2bebd065d384d171b681f8eb5f4f4fa9266981", 3869756, 4299),
    ("Teal_Shirt_Male_LowPoly_20261204__orig__4300_UAL65_tex512.glb", "0e9e324d183f9ff8fcbd8e667df21a09ec3d0d4aed34a30d1150f86c9f0ebe44", 3812168, 4230),
    ("White_Tee_Male_Jeans_LowPoly_20261204__orig__4300_UAL65_tex512.glb", "87f412c2ca9c130b1f2fdf1fca0e97af99a4c792ddb99b1824f99361a6ccfc9c", 3182800, 4256),
    ("GTA_SA_Chef_NPC_3D_20261204__orig__4300_UAL65_tex512.glb", "7dc6714ff3b5523929c12703be65fa8b0c5e6badfc661374fd309d98cc07bce0", 3393696, 4300),
    ("GTA_SA_Female_Floral_Blouse_3D_20261204__orig__4300_UAL65_tex512.glb", "3d080e1450334b5ff3e820ae216f31f851e92b863b6d6716a99632d3ed583343", 3529908, 4234),
    ("ps2_gta_wick_locs_character_20261204__orig__4300_UAL65_tex512.glb", "77ced2ab63c4b37ee7f298bf946f09998ea633c796f7750590e3719667aa7018", 3352288, 4296),
    ("GTA_SA_Boricua_Sofia_3D_20261204__orig__4300_UAL65_tex512.glb", "69773d6c7d1f38b88b8abf26c734eeb990ca39056cb4e6f6a3e64e8915dc8403", 3448584, 4240),
    ("Hoodie_Crossbody_Male_from_Codex_pack__orig__4300_UAL65_tex512.glb", "37738c6600ce72f6327b501705bcf39fa4dbf58d4d0125a06c7016bb59f43e20", 3867120, 4240),
    ("Tuxedo_Male_from_Codex_pack__orig__4300_UAL65_tex512.glb", "902ec8e935c0507790df358b712801aa1c43f803d771b1dc28ccde30e3ae0a77", 3697692, 4298),
    ("Black_Tee_Cargo_Boots_Male__1212__4300_UAL65_tex512.glb", "b8d3ab0a7ca349ef3d0b77abd76988d50c3cb4f412bc495dc4cbaf4ffc997662", 3123428, 4233),
    ("Crop_Tank_Cargo_Female__1212__4300_UAL65_tex512.glb", "f02a2d6958e824f5a46ea43358ef56222270ffaa90268633b08dc4986864e6c3", 3173248, 4210),
    ("Dragon_Suit_Male__1212__4300_UAL65_tex512.glb", "c6c412975f7e24357f4f1c7da005bf762b46624c27afcde076d92f32e10e9daa", 3023268, 4212),
    ("Dreadlock_Male_Black_Tee__1212__4300_UAL65_tex512.glb", "f1afa8f29563a15ba559e5b404cc55c240549edcf64e8741afcdb0270f9c0d8a", 3216432, 4284),
    ("Leather_Jacket_Female__1212__4300_UAL65_tex512.glb", "94e23d940a2621789499ff47d0df52f00333b35a00c26075e05948c86b613ced", 3384684, 4297),
    ("White_Tee_Male_Jeans__1212__4300_UAL65_tex512.glb", "2a9b4f6a7e56300fd948ec2d2c2891ee6fdd475e79e6805fcc79f3501189c195", 3182736, 4256),
    ("big5__1212__4300_UAL65_tex512.glb", "a83c93cb14d7e19162a288fbf1c6750150b43f1b95b25cbfc61345e9c9e237af", 4014788, 4242),
    ("big6__1212__4300_UAL65_tex512.glb", "93c624118c04cf6a1a972e180884b42720dac61cbf652bfa8cb2bb1b8d2fd0e5", 4099604, 4213),
    ("big7__1212__4300_UAL65_tex512.glb", "2e9c0a5c1c046396ff3d1b482e1b4c8679cc5f84bcbf3241fa61dbe4e6ee0f20", 3914180, 4226),
    ("Dreadlock_Male_Jeans__1212__4300_UAL65_tex512.glb", "357c57a472a77a67f9ccb7f6923e27f642e2e2a6a86ab6de80af51287a5bf58a", 3404780, 4286),
    ("big1__1212__4300_UAL65_tex512.glb", "42c0d3c718f2c052d95b20d9260abafb41a68925b2257435eb35463797b41904", 3810284, 4298),
    ("big2__1212__4300_UAL65_tex512.glb", "58c520cadc0c0597ed6d6a3a3c3733f0cbc030d5605b36f5fe1c4e9ad3579719", 3668544, 4282),
    ("big3__1212__4300_UAL65_tex512.glb", "b9eb6bf08269cc41c62702abc31e00ea915a62dbbab4b950fe979951a7e433f0", 4009124, 4246),
    ("big4__1212__4300_UAL65_tex512.glb", "6682b994ce7d609dfc3f9cf7b7e9656d18caeb96483cd2e15566068212ca62ad", 3966968, 4298),
    ("GTA_SA_Brown_Tracksuit_Wicks__1212__4300_UAL65_tex512.glb", "9cdf6be47af70d1eedb0da9dbc0ec63f50d9887731fad4c282aac29fae2fa32e", 4086248, 4298),
    ("GTA_SA_Female_Cargo_Pants__1212__4300_UAL65_tex512.glb", "8cca2387eae1c2a293342c34deec7eca9d815ba1a81cb66ab45ea9c77e3d099e", 4017128, 4236),
    ("GTA_SA_Female_Maxi_Skirt__1212__4300_UAL65_tex512.glb", "98cb3b34e51b71878037067f6f42cd688acd551195678ac6d854d1cf338530cb", 4132380, 4298),
    ("big0_1206__1212__4300_UAL65_tex512.glb", "5fe0446236adf4fd9a354a19c3751b32d1459b5c18035ecd9462d628ae3b270f", 4133716, 4240),
    ("big_1211_2__1212__4300_UAL65_tex512.glb", "d78abb0dfceabf08405bc5b0c2d02cb9571963b77e854fe5dc46e73a258b0cb5", 3819000, 4284),
    ("GTA_SA_Boricua_Jeans_Male__1212__4300_UAL65_tex512.glb", "82759a36264d33c5d2a3aca8cf15bb39f978a6b9a0c56c98c641aa736756148a", 3818568, 4226),
    ("GTA_SA_Female_Asymmetrical_Skirt__1212__4300_UAL65_tex512.glb", "a6e8043f687492887ba04d7bd9df28d99958d27c9e6298e84076a48b7451625d", 4036996, 4288),
    ("GTA_SA_PR_Baseball_Blue_Male__1212__4300_UAL65_tex512.glb", "6e1b0104229fab3613841e63269b499bb481f5590c9ff5973c60af10e2287a01", 3661060, 3000),
    ("GTA_SA_Shirtless_Tattoo_Wicks__1212__4300_UAL65_tex512.glb", "905403d6478972308d5dede6b3c0049a5f084b73d92f254808c71916a53ce3a7", 4103652, 4298),
    ("big_1211_1__1212__4300_UAL65_tex512.glb", "aa6c1f2b0358f92b67f943dc0af27294980d57ecf6c0fa5540ec9d33ad955c1b", 3556932, 4216),
    ("GTA_SA_Female_Mini_Dress__1212__4300_UAL65_tex512.glb", "0c6004afd639dbbef50174c517bc47b8c02362b251e1538f1ae392a355c82a1f", 3751140, 4242),
    ("GTA_SA_Leo_Brown_Shirt__1212__4300_UAL65_tex512.glb", "d713869c1b51fe235da212169688830e7fbd8f40c6c97b08324dba421b89968c", 3923428, 4228),
    ("GTA_SA_Red_Shirt_Hat_Male__1212__4300_UAL65_tex512.glb", "d0c7b77d49258146f9c38336d828997135358ebe50a89cbe596487b98e74e6f8", 3936188, 4224),
    ("GTA_SA_Tech_Vest_Crocs__1212__4300_UAL65_tex512.glb", "1e8725f5560a84ee65501f6f9787f781a82f5f39625c71ab4e7a2e9fca20ccae", 4037156, 4218),
    ("big_1211_0__1212__4300_UAL65_tex512.glb", "078c998386bbabbfed78188e8543a8da8d168076174dfc0b77e263fe3ab0ec8c", 3855616, 4230),
    ("GTA_SA_Wicks_Chains_Male__1212__4300_UAL65_tex512.glb", "e639841bbecf5ec44e561672c49a4c29302fe5a47b8a6e28525ec3b97a8cfd45", 3993636, 4298),
    ("Sandro_Baez__1212__4300_UAL65_tex512.glb", "46d8f16531ecb290fbb0c648af517bc1688a96f6d73415a81cf5b2d86b6ae535", 4002460, 4228),
    ("Spiked_Hair_Male_Cargo__1212__4300_UAL65_tex512.glb", "972edd41cf54c64427884a4db81c12b16cac0b92859fb63ae0bdc7e8e2d24283", 3194528, 4241),
    ("Teal_Jacket_Female_A_Pose__1212__4300_UAL65_tex512.glb", "6de83bff12c65fc1836c8f54b078da24ac65540b43b9502fec463eec046c4d05", 4013492, 4220),
    ("Teal_Shirt_Male_A_Pose__1212__4300_UAL65_tex512.glb", "bef4f2ef336568ab03be19023f50d4583cea92b67ad5dadc4b84c4687d2f5755", 3798964, 4222),
    ("Generic_Female_Base_Mannequin__1212__4300_UAL65_tex512.glb", "8c0100ce1ad88f01f56b675eb7f894936a1eb390976e84f2b18c748a3a282f53", 2797948, 4136),
    ("Generic_Male_Base_Mannequin__1212__4300_UAL65_tex512.glb", "1a794dd72c5e35fe59f89d8693e113d2342552b4027f50ad4f5d821682e42cd4", 2795276, 3832),
    ("Horned_Wicks_Male_No_Cape__1212__4300_UAL65_tex512.glb", "dba4e129ef0ca6a0bb5cb2070ce2996ffec91241297875007b8a53385aaaadfa", 3819852, 4214),
    ("Kiko_A_Pose__1212__4300_UAL65_tex512.glb", "d635d7bcfae1a8e349f80d2c977c993f6becf683568b4310951c7ec674b0ede4", 3939476, 4292),
]


def sha256_file(path, chunk=4 * MIB):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def expected_table(manifest_csv=None):
    """{game_file: {"sha256", "bytes", "triangles"}} from a manifest CSV, or the built-in delivery table."""
    if manifest_csv:
        out = {}
        with open(manifest_csv, newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                if r.get("game_file"):
                    out[r["game_file"]] = {"sha256": r["game_sha256"].lower(), "bytes": int(r["game_bytes"]),
                                           "triangles": int(r["game_tris"])}
        return out
    return {n: {"sha256": s, "bytes": b, "triangles": t} for n, s, b, t in EXPECTED}


def glb_counts(raw):
    """Header checks and counts from a GLB's JSON chunk (the rules of edon_audit._count_gltf_json)."""
    if len(raw) < 20 or raw[:4] != b"glTF":
        raise ValueError("not a GLB (bad magic or too short)")
    version, total = struct.unpack_from("<II", raw, 4)
    if version != 2:
        raise ValueError("GLB version %d, expected 2" % version)
    if total != len(raw):
        raise ValueError("GLB header length %d but %d bytes present (truncated or padded)" % (total, len(raw)))
    clen, ctype = struct.unpack_from("<I4s", raw, 12)
    if ctype != b"JSON" or 20 + clen > len(raw):
        raise ValueError("first GLB chunk is not a complete JSON chunk")
    j = json.loads(raw[20:20 + clen].decode("utf-8"))
    acc = j.get("accessors", [])
    verts = tris = 0
    for m in j.get("meshes", []):
        for p in m.get("primitives", []):
            pos = p.get("attributes", {}).get("POSITION")
            if pos is not None:
                verts += acc[pos]["count"]
            n = acc[p["indices"]]["count"] if "indices" in p else (acc[pos]["count"] if pos is not None else 0)
            mode = p.get("mode", 4)
            if mode == 4:
                tris += n // 3
            elif mode in (5, 6):
                tris += max(0, n - 2)
    skins = j.get("skins", [])
    samplers = j.get("samplers", [])
    nearest = bool(samplers) and all(s.get("magFilter") == 9728 and s.get("minFilter") in (9728, 9984)
                                     for s in samplers)
    return {"vertices": verts, "triangles": tris,
            "joints": max((len(s.get("joints", [])) for s in skins), default=0),
            "clips": len(j.get("animations", [])), "samplers": len(samplers), "samplers_nearest": nearest}


def safe_member(name):
    """A member name that cannot escape a folder: no absolute paths, no drive letters, no '..'."""
    n = name.replace("\\", "/")
    return not (n.startswith("/") or (len(n) > 1 and n[1] == ":") or ".." in n.split("/"))


def check_zip(path, expect_sha=None, expect_bytes=None):
    """Size, SHA-256 and every member CRC of one zip. Returns a dict with "ok"."""
    rep = {"file": os.path.basename(path), "bytes": os.path.getsize(path)}
    rep["sha256"] = sha256_file(path)
    problems = []
    if expect_bytes is not None and rep["bytes"] != expect_bytes:
        problems.append("size %d, expected %d" % (rep["bytes"], expect_bytes))
    if expect_sha is not None and rep["sha256"] != expect_sha:
        problems.append("sha256 %s, expected %s" % (rep["sha256"], expect_sha))
    try:
        with zipfile.ZipFile(path) as zf:
            bad = zf.testzip()
            names = zf.namelist()
        if bad:
            problems.append("CRC error in member %s" % bad)
        unsafe = [n for n in names if not safe_member(n)]
        if unsafe:
            problems.append("unsafe member paths: %s" % unsafe[:5])
        rep["members"] = len(names)
        rep["glb_members"] = sum(1 for n in names if n.lower().endswith(".glb"))
    except zipfile.BadZipFile as e:
        problems.append("not a readable zip: %s" % e)
    rep["problems"] = problems
    rep["ok"] = not problems
    return rep


def plan_parts(infos, cap):
    """Greedy bins of members by their compressed size; a member larger than a whole part gets its own part."""
    bins, cur, size = [], [], 0
    for zi in infos:
        need = int(zi.compress_size * 1.02) + 1024 + len(zi.filename) * 2
        if cur and size + need > cap:
            bins.append(cur)
            cur, size = [], 0
        cur.append(zi)
        size += need
    if cur:
        bins.append(cur)
    return bins


def pack(src, out_dir=None, part_mib=24.0, verify_source=True):
    """Repack src into normal zips of at most part_mib MiB each, plus TRANSFER.json and a copy of this script."""
    cap = int(part_mib * MIB)
    if verify_source:
        is_delivery = os.path.basename(src) == ZIP_NAME
        chk = check_zip(src, ZIP_SHA256 if is_delivery else None, ZIP_BYTES if is_delivery else None)
        if not chk["ok"]:
            raise SystemExit("STOP: %s failed its check: %s\nDownload it again from the Claude app and re-run."
                             % (src, "; ".join(chk["problems"])))
    stem = os.path.splitext(os.path.basename(src))[0]
    out_dir = out_dir or os.path.join(os.path.dirname(os.path.abspath(src)), stem + "_TRANSFER")
    os.makedirs(out_dir, exist_ok=True)
    with zipfile.ZipFile(src) as zf:
        infos = sorted(zf.infolist(), key=lambda z: (z.filename.lower().endswith(".glb"), z.filename))
        infos = [z for z in infos if not z.is_dir()]
        budget = cap - PART_RESERVE
        for _attempt in range(6):
            bins = plan_parts(infos, budget)
            n = len(bins)
            parts, too_big = [], False
            for i, members in enumerate(bins, 1):
                name = "%s_part%dof%d.zip" % (stem, i, n)
                path = os.path.join(out_dir, name)
                entries = []
                with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zo:
                    for zi in members:
                        data = zf.read(zi.filename)
                        base = zi.filename.replace("\\", "/")
                        entries.append({"name": base, "bytes": len(data), "crc32": "%08x" % (zlib.crc32(data) & 0xFFFFFFFF),
                                        "sha256": sha256_bytes(data)})
                        zo.writestr(base, data)
                    info = {"tool": TOOL, "part": i, "of": n, "source": os.path.basename(src),
                            "source_sha256": chk["sha256"] if verify_source else None, "entries": entries}
                    zo.writestr("PART_INFO_%dof%d.json" % (i, n), json.dumps(info, indent=1))
                size = os.path.getsize(path)
                if size > cap:
                    too_big = True
                parts.append({"name": name, "bytes": size, "sha256": sha256_file(path), "entries": entries})
            if not too_big:
                break
            for p in parts:
                os.remove(os.path.join(out_dir, p["name"]))
            budget = int(budget * 0.9)
        else:
            raise SystemExit("could not fit the parts under %.1f MiB" % part_mib)
    transfer = {"tool": TOOL, "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "source": {"name": os.path.basename(src), "bytes": os.path.getsize(src),
                           "sha256": chk["sha256"] if verify_source else None,
                           "matches_delivery_record": bool(verify_source and chk["sha256"] == ZIP_SHA256)},
                "part_cap_bytes": cap, "glb_count": sum(1 for p in parts for e in p["entries"]
                                                        if e["name"].lower().endswith(".glb")),
                "parts": parts}
    with open(os.path.join(out_dir, "TRANSFER.json"), "w") as f:
        json.dump(transfer, f, indent=1)
    me = os.path.abspath(__file__)
    if os.path.isfile(me):
        shutil.copyfile(me, os.path.join(out_dir, "edon_transfer.py"))
    return out_dir, transfer


def _collect(paths):
    zips, transfers, csvs = [], [], []
    for p in paths:
        cand = [p] if os.path.isfile(p) else sorted(glob.glob(os.path.join(p, "**", "*"), recursive=True))
        for f in cand:
            low = os.path.basename(f).lower()
            if not os.path.isfile(f):
                continue
            with open(f, "rb") as fh:
                head = fh.read(4)
            if head == b"PK\x03\x04":
                zips.append(f)
            elif low.endswith(".json") and "transfer" in low:
                transfers.append(f)
            elif low.endswith(".csv") and "manifest" in low:
                csvs.append(f)
    return zips, transfers, csvs


def verify(paths, manifest_csv=None, transfer_json=None, extract_dir=None):
    """Every GLB in the given zips (or folders of zips) against the expected table. Returns the report dict."""
    zips, transfers, csvs = _collect(paths)
    rep = {"tool": TOOL, "inputs": [os.path.abspath(p) for p in paths], "zips_found": len(zips), "problems": []}
    if manifest_csv is None and csvs:
        for c in csvs:                                    # use a supplied manifest only if it is the delivered one
            if sha256_file(c) == MANIFEST_SHA256:
                manifest_csv = c
                break
    rep["expected_from"] = manifest_csv or "built-in delivery table (delivery_manifest.csv, sha256 8150fd7e...)"
    expected = expected_table(manifest_csv)
    rep["expected_glbs"] = len(expected)
    transfer_json = transfer_json or (transfers[0] if transfers else None)
    by_sha = {}
    for z in zips:
        by_sha.setdefault(sha256_file(z), z)
    if transfer_json:
        with open(transfer_json) as f:
            tr = json.load(f)
        part_rep = []
        for p in tr.get("parts", []):
            hit = by_sha.get(p["sha256"])
            part_rep.append({"part": p["name"], "found": hit is not None,
                             "as": os.path.basename(hit) if hit else None})
            if hit is None:
                rep["problems"].append("part missing or altered: %s (sha256 %s...)" % (p["name"], p["sha256"][:12]))
        rep["transfer"] = {"file": os.path.basename(transfer_json), "parts": part_rep,
                           "source_sha256": tr.get("source", {}).get("sha256")}
    seen, glbs, zip_reports = {}, [], []
    if extract_dir:
        os.makedirs(extract_dir, exist_ok=True)
    for sha, z in sorted(by_sha.items(), key=lambda kv: kv[1]):
        zr = {"file": os.path.basename(z), "sha256": sha, "bytes": os.path.getsize(z)}
        if sha == ZIP_SHA256:
            zr["note"] = "the original delivery zip (sha256 matches the delivery record)"
        try:
            with zipfile.ZipFile(z) as zf:
                bad = zf.testzip()
                if bad:
                    rep["problems"].append("%s: CRC error in %s" % (zr["file"], bad))
                for zi in zf.infolist():
                    if not zi.filename.lower().endswith(".glb"):
                        continue
                    base = os.path.basename(zi.filename.replace("\\", "/"))
                    data = zf.read(zi.filename)
                    g = {"file": base, "from": zr["file"], "bytes": len(data), "sha256": sha256_bytes(data)}
                    try:
                        g.update(glb_counts(data))
                    except (ValueError, KeyError, IndexError, json.JSONDecodeError) as e:
                        g["glb_error"] = str(e)
                    exp = expected.get(base)
                    issues = []
                    if exp is None:
                        issues.append("not in the manifest")
                    else:
                        if g["sha256"] != exp["sha256"]:
                            issues.append("sha256 differs")
                        if g["bytes"] != exp["bytes"]:
                            issues.append("bytes %d vs %d" % (g["bytes"], exp["bytes"]))
                        if "glb_error" in g:
                            issues.append(g["glb_error"])
                        else:
                            if g["triangles"] != exp["triangles"]:
                                issues.append("triangles %d vs %d" % (g["triangles"], exp["triangles"]))
                            if manifest_csv is None and g["joints"] != EXPECTED_JOINTS:
                                issues.append("joints %d vs %d" % (g["joints"], EXPECTED_JOINTS))
                            if manifest_csv is None and g["clips"] != EXPECTED_CLIPS:
                                issues.append("clips %d vs %d" % (g["clips"], EXPECTED_CLIPS))
                    g["issues"] = issues
                    g["verified"] = not issues
                    if base in seen:
                        g["duplicate_of"] = seen[base]
                        if seen[base] != g["sha256"]:
                            rep["problems"].append("two different copies of %s" % base)
                        continue
                    seen[base] = g["sha256"]
                    glbs.append(g)
                    if extract_dir and g["verified"]:
                        with open(os.path.join(extract_dir, base), "wb") as fo:
                            fo.write(data)
        except zipfile.BadZipFile as e:
            rep["problems"].append("%s: not a readable zip (%s)" % (zr["file"], e))
        zip_reports.append(zr)
    rep["zips"] = zip_reports
    rep["glbs"] = glbs
    ok = [g for g in glbs if g["verified"]]
    rep["verified"] = len(ok)
    rep["mismatched"] = [{"file": g["file"], "issues": g["issues"]} for g in glbs if not g["verified"]]
    rep["missing"] = sorted(set(expected) - set(seen))
    rep["triangles_verified_total"] = sum(g["triangles"] for g in ok)
    rep["all_samplers_nearest"] = all(g.get("samplers_nearest") for g in ok) if ok else None
    rep["extracted_to"] = os.path.abspath(extract_dir) if extract_dir else None
    rep["ok"] = (len(ok) == len(expected) and not rep["mismatched"] and not rep["missing"] and not rep["problems"])
    return rep


def find_default_zip():
    for d in SEARCH_DIRS:
        p = os.path.join(d, ZIP_NAME)
        if os.path.isfile(p):
            return p
    return None


def _print_pack(out_dir, tr):
    print("Source OK: %s, %d bytes, sha256 %s" % (tr["source"]["name"], tr["source"]["bytes"], tr["source"]["sha256"]))
    print("matches the delivery record: %s" % tr["source"]["matches_delivery_record"])
    print("Wrote %d parts (%d GLBs) to %s" % (len(tr["parts"]), tr["glb_count"], out_dir))
    for p in tr["parts"]:
        print("  %-48s %6.1f MiB  sha256 %s..." % (p["name"], p["bytes"] / MIB, p["sha256"][:16]))
    print("\nUpload ALL of these to Sigma in one message: the %d part zips, TRANSFER.json and edon_transfer.py." % len(tr["parts"]))
    print("Then ask Sigma to run:\n  python3 -I /mnt/user-data/uploads/edon_transfer.py verify /mnt/user-data/uploads "
          "--extract /home/claude/edon_v95_game --report /home/claude/edon_v95_game/verify.json")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv:                                             # Pydroid: press Run
        src = find_default_zip()
        if not src:
            print("Could not find %s in %s.\nDownload it from the Claude app first (it saves to Download)."
                  % (ZIP_NAME, ", ".join(SEARCH_DIRS[:2])))
            return 2
        print("Found %s; checking %d bytes (this takes a minute on a phone)..." % (src, os.path.getsize(src)))
        out_dir, tr = pack(src)
        _print_pack(out_dir, tr)
        return 0
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("zip")
    p = sub.add_parser("pack")
    p.add_argument("zip")
    p.add_argument("--out")
    p.add_argument("--part-mib", type=float, default=24.0)
    v = sub.add_parser("verify")
    v.add_argument("paths", nargs="+")
    v.add_argument("--manifest")
    v.add_argument("--transfer")
    v.add_argument("--extract")
    v.add_argument("--report")
    a = ap.parse_args(argv)
    if a.cmd == "check":
        is_delivery = os.path.basename(a.zip) == ZIP_NAME
        r = check_zip(a.zip, ZIP_SHA256 if is_delivery else None, ZIP_BYTES if is_delivery else None)
        print(json.dumps(r, indent=1))
        return 0 if r["ok"] else 3
    if a.cmd == "pack":
        out_dir, tr = pack(a.zip, a.out, a.part_mib)
        _print_pack(out_dir, tr)
        return 0
    r = verify(a.paths, a.manifest, a.transfer, a.extract)
    if a.report:
        os.makedirs(os.path.dirname(os.path.abspath(a.report)), exist_ok=True)
        with open(a.report, "w") as f:
            json.dump(r, f, indent=1)
    print("VERIFY %s: %d of %d GLBs match the delivery manifest (sha256, bytes, triangles, joints, clips)"
          % ("PASS" if r["ok"] else "FAIL", r["verified"], r["expected_glbs"]))
    for m in r["mismatched"][:20]:
        print("  MISMATCH %s: %s" % (m["file"], "; ".join(m["issues"])))
    if r["missing"]:
        print("  MISSING %d: %s%s" % (len(r["missing"]), ", ".join(r["missing"][:8]), " ..." if len(r["missing"]) > 8 else ""))
    for pr in r["problems"]:
        print("  PROBLEM %s" % pr)
    if r["ok"]:
        print("  triangles (sum of the 76): %d; samplers all NEAREST: %s" % (r["triangles_verified_total"], r["all_samplers_nearest"]))
    return 0 if r["ok"] else 3


if __name__ == "__main__":
    sys.exit(main())
