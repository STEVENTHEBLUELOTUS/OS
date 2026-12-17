# Count zero-length normals and zero-area triangles in GLBs (stdlib + numpy; reads the JSON and BIN chunks only)
import json, struct, sys, glob
import numpy as np
CT = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8}
NC = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4}
def acc(g, b, i):
    a = g["accessors"][i]; bv = g["bufferViews"][a["bufferView"]]
    dt = np.dtype(CT[a["componentType"]]); n = NC[a["type"]]
    off = bv.get("byteOffset", 0) + a.get("byteOffset", 0); stride = bv.get("byteStride", 0) or dt.itemsize * n
    raw = np.frombuffer(b, dtype=np.uint8, count=stride * (a["count"] - 1) + dt.itemsize * n, offset=off)
    out = np.lib.stride_tricks.as_strided(raw, shape=(a["count"], dt.itemsize * n), strides=(stride, 1)).copy()
    return out.view(dt).reshape(a["count"], n)
tot = {"files": 0, "files_with_zero_normals": 0, "normals": 0, "zero_normals": 0, "triangles": 0, "zero_area_triangles": 0}
for f in sorted(glob.glob(sys.argv[1] + "/*.glb")):
    d = open(f, "rb").read()
    jl = struct.unpack_from("<I", d, 12)[0]; g = json.loads(d[20:20 + jl]); bl = struct.unpack_from("<I", d, 20 + jl)[0]
    b = d[28 + jl:28 + jl + bl]
    z = 0
    for m in g["meshes"]:
        for p in m["primitives"]:
            P = acc(g, b, p["attributes"]["POSITION"]).astype(np.float64)
            if "NORMAL" in p["attributes"]:
                N = acc(g, b, p["attributes"]["NORMAL"]).astype(np.float64)
                k = int((np.linalg.norm(N, axis=1) < 1e-6).sum()); z += k
                tot["normals"] += len(N); tot["zero_normals"] += k
            I = acc(g, b, p["indices"]).ravel().astype(np.int64) if "indices" in p else np.arange(len(P))
            T = I.reshape(-1, 3); tot["triangles"] += len(T)
            ar = np.linalg.norm(np.cross(P[T[:, 1]] - P[T[:, 0]], P[T[:, 2]] - P[T[:, 0]]), axis=1)
            tot["zero_area_triangles"] += int((ar < 1e-12).sum())
    tot["files"] += 1; tot["files_with_zero_normals"] += int(z > 0)
print(json.dumps(tot))
