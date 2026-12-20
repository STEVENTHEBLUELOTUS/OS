"""Training data policy (V9.10.3). Steven's override of 2026-12-19 (it supersedes the earlier no-synthetic rule):

  "real + synthetic + simulated + integrated-reality training ALL allowed, provided every example is labeled by source
   type, validation stays frozen real-only, promotion only on measured improvement, and no regression ever replaces
   the best checkpoint/model."

Each part refuses rather than guesses:
  label(rows, registry)        every row takes its source type from the source registry. The registry governs: a row
                               that states another type is refused, never relabelled (the wave-2 grade found a pack
                               whose per-record label let a synthetic source into validation). Unknown sources and
                               rows without a group are refused.
  FrozenVal.freeze(...)        the validation set, written once: real rows only, chosen by whole group (a group never
                               straddles train and val; the non-real rows of a val group, e.g. synthetic variants of a
                               val clip, are dropped from training), as a manifest with the SHA-256 of its group and row
                               ids. FrozenVal.load(...).split(rows) gives train/val/dropped from the manifest and
                               refuses data whose val rows are missing or are no longer real. A manifest is never
                               overwritten.
  Registry(dir)                checkpoints kept by SHA-256 with an append-only history. propose() promotes a
                               candidate only when it was measured on the frozen manifest (same hash, same metric) and
                               beats the best by more than the margin; a regression or a tie is recorded and the best
                               stays. A checkpoint file is never overwritten or deleted.

  python3 -I edon_studio/training_policy.py init REGISTRY_DIR MANIFEST.json METRIC higher|lower
  python3 -I edon_studio/training_policy.py propose REGISTRY_DIR CHECKPOINT METRICS.json [--margin X]
  python3 -I edon_studio/training_policy.py status REGISTRY_DIR
METRICS.json: {"metric": "top4", "value": 0.9437, "val_manifest_sha256": "<hash>", "n_val": 3225, "run_id": "..."}.
Exit codes: 0 promoted / ok, 3 rejected or refused, 2 usage.
"""
from __future__ import annotations

import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

VERSION = "9.10.3"
SOURCE_TYPES = ("real", "synthetic", "simulated", "integrated")
MANIFEST_FORMAT = "edon-frozen-val/1"


class PolicyRefused(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _sha_list(xs) -> str:
    h = hashlib.sha256()
    for x in sorted(str(v) for v in xs):
        h.update(x.encode() + b"\n")
    return h.hexdigest()


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# ---------------------------------------------------------------------------------------------------------- labels
def label(rows, registry: dict) -> list[dict]:
    """rows: dicts with id, source_id, group_id (and optionally a stated source_type). registry: source_id ->
    {"type": one of SOURCE_TYPES, ...}. Returns copies with source_type set from the registry."""
    bad, out, seen = [], [], set()
    for k, v in registry.items():
        if not isinstance(v, dict) or v.get("type") not in SOURCE_TYPES:
            bad.append(f"registry {k!r}: type {v.get('type') if isinstance(v, dict) else v!r} is not one of {SOURCE_TYPES}")
    for r in rows:
        rid = r.get("id")
        if rid is None or rid in seen:
            bad.append(f"row id {rid!r}: missing or repeated")
            continue
        seen.add(rid)
        src = registry.get(r.get("source_id"))
        if src is None:
            bad.append(f"row {rid!r}: source {r.get('source_id')!r} is not in the registry")
            continue
        if r.get("group_id") in (None, ""):
            bad.append(f"row {rid!r}: no group_id (a row is never split on its own)")
            continue
        stated = r.get("source_type")
        if stated is not None and stated != src["type"]:
            bad.append(f"row {rid!r}: states {stated!r}, the registry says {src['type']!r}")
            continue
        out.append({**r, "source_type": src["type"]})
    if bad:
        raise PolicyRefused(f"{len(bad)} problem(s): " + "; ".join(bad[:8]))
    return out


def counts_by_source(rows) -> dict:
    c = {t: 0 for t in SOURCE_TYPES}
    for r in rows:
        c[r["source_type"]] += 1
    return c


# ---------------------------------------------------------------------------------------------------------- frozen val
class FrozenVal:
    def __init__(self, manifest: dict, path: Path | None = None):
        if manifest.get("format") != MANIFEST_FORMAT:
            raise PolicyRefused(f"not a frozen val manifest: {manifest.get('format')!r}")
        if _sha_list(manifest["groups"]) != manifest["groups_sha256"] or _sha_list(manifest["rows"]) != manifest["rows_sha256"]:
            raise PolicyRefused("manifest ids do not match their SHA-256 (edited after freezing?)")
        self.m = manifest
        self.path = path
        self.groups = set(manifest["groups"])
        self.rows = set(manifest["rows"])

    @property
    def sha256(self) -> str:
        return hashlib.sha256((self.m["groups_sha256"] + self.m["rows_sha256"]).encode()).hexdigest()

    @classmethod
    def freeze(cls, rows, path: Path, fraction=0.15, seed="edon") -> "FrozenVal":
        """Pick whole groups that hold real rows (ordered by SHA-256 of seed + group id) until their real rows reach
        `fraction` of all real rows; write the manifest to `path` (refused if it exists)."""
        path = Path(path)
        if path.exists():
            raise PolicyRefused(f"{path}: a frozen manifest is never overwritten")
        real = [r for r in rows if r["source_type"] == "real"]
        if not real:
            raise PolicyRefused("no real rows: validation must be real-only")
        per_group = {}
        for r in real:
            per_group.setdefault(str(r["group_id"]), []).append(r["id"])
        order = sorted(per_group, key=lambda g: hashlib.sha256(f"{seed}\0{g}".encode()).hexdigest())
        want = max(1, round(fraction * len(real)))
        groups, val_rows = [], []
        for g in order:
            if len(val_rows) >= want:
                break
            groups.append(g)
            val_rows += per_group[g]
        if len(groups) == len(per_group):
            raise PolicyRefused("every real group would be validation: nothing real left to train on")
        m = {"format": MANIFEST_FORMAT, "version": VERSION, "created": _now(), "seed": seed, "fraction": fraction,
             "groups": sorted(groups), "rows": sorted(str(x) for x in val_rows),
             "groups_sha256": _sha_list(groups), "rows_sha256": _sha_list(val_rows),
             "real_rows_total": len(real), "rule": "real rows of whole groups; non-real rows of val groups never train"}
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(m, indent=1))
        return cls(m, path)

    @classmethod
    def load(cls, path: Path) -> "FrozenVal":
        return cls(json.loads(Path(path).read_text()), Path(path))

    def split(self, rows):
        """(train, val, dropped). Refuses data that lost a val row or turned one non-real."""
        val, train, dropped = [], [], []
        present = set()
        for r in rows:
            rid, g = str(r["id"]), str(r["group_id"])
            if rid in self.rows:
                present.add(rid)
                if r["source_type"] != "real":
                    raise PolicyRefused(f"val row {rid!r} is {r['source_type']!r}: validation stays real-only")
                if g not in self.groups:
                    raise PolicyRefused(f"val row {rid!r} moved to group {g!r}, outside the frozen val groups")
                val.append(r)
            elif g in self.groups:
                dropped.append(r)     # a val group's other rows (new real rows, synthetic variants) never train
            else:
                train.append(r)
        missing = self.rows - present
        if missing:
            raise PolicyRefused(f"{len(missing)} frozen val row(s) missing from the data, e.g. {sorted(missing)[:3]}")
        return train, val, dropped


# ---------------------------------------------------------------------------------------------------------- registry
class Registry:
    def __init__(self, d: Path):
        self.dir = Path(d)
        self.cfg_p = self.dir / "registry.json"
        self.best_p = self.dir / "best.json"
        self.hist_p = self.dir / "history.jsonl"
        if not self.cfg_p.exists():
            raise PolicyRefused(f"{self.dir}: not a registry (run init)")
        self.cfg = json.loads(self.cfg_p.read_text())

    @classmethod
    def init(cls, d: Path, val_manifest_sha256: str, metric: str, higher_is_better: bool) -> "Registry":
        d = Path(d)
        if (d / "registry.json").exists():
            raise PolicyRefused(f"{d}: a registry is already there")
        (d / "checkpoints").mkdir(parents=True, exist_ok=True)
        (d / "registry.json").write_text(json.dumps({"format": "edon-checkpoint-registry/1", "version": VERSION,
                                                     "created": _now(), "val_manifest_sha256": val_manifest_sha256,
                                                     "metric": metric, "higher_is_better": bool(higher_is_better)},
                                                    indent=1))
        return cls(d)

    def best(self) -> dict | None:
        return json.loads(self.best_p.read_text()) if self.best_p.exists() else None

    def history(self) -> list[dict]:
        return [json.loads(x) for x in self.hist_p.read_text().splitlines()] if self.hist_p.exists() else []

    def _log(self, rec: dict) -> None:
        with open(self.hist_p, "a") as f:
            f.write(json.dumps(rec) + "\n")

    def _store(self, ckpt: Path) -> str:
        h = sha256_file(ckpt)
        dst = self.dir / "checkpoints" / (h + "".join(Path(ckpt).suffixes[-1:]))
        if not dst.exists():
            tmp = dst.with_name(dst.name + ".part")
            shutil.copyfile(ckpt, tmp)
            if sha256_file(tmp) != h:
                tmp.unlink()
                raise PolicyRefused("checkpoint changed while it was copied")
            tmp.rename(dst)
        return h

    def propose(self, ckpt: Path, metrics: dict, margin: float = 0.0) -> dict:
        rec = {"at": _now(), "run_id": metrics.get("run_id"), "metric": metrics.get("metric"),
               "value": metrics.get("value"), "n_val": metrics.get("n_val"),
               "val_manifest_sha256": metrics.get("val_manifest_sha256"), "margin": margin}
        verdict = None
        if metrics.get("val_manifest_sha256") != self.cfg["val_manifest_sha256"]:
            verdict = "REFUSED_VAL_MISMATCH"
        elif metrics.get("metric") != self.cfg["metric"]:
            verdict = "REFUSED_METRIC_MISMATCH"
        elif not isinstance(metrics.get("value"), (int, float)) or metrics["value"] != metrics["value"]:
            verdict = "REFUSED_NO_MEASUREMENT"
        if verdict:
            rec["verdict"] = verdict
            self._log(rec)
            return rec
        rec["sha256"] = self._store(Path(ckpt))
        best = self.best()
        v = float(metrics["value"])
        if best is None:
            verdict = "PROMOTED_BASELINE"
        else:
            gain = (v - best["value"]) if self.cfg["higher_is_better"] else (best["value"] - v)
            rec["gain"] = gain
            verdict = "PROMOTED" if gain > margin else ("REJECTED_TIE" if gain >= -1e-15 else "REJECTED_REGRESSION")
        rec["verdict"] = verdict
        if verdict.startswith("PROMOTED"):
            new = {"sha256": rec["sha256"], "value": v, "metric": self.cfg["metric"], "run_id": rec["run_id"],
                   "val_manifest_sha256": self.cfg["val_manifest_sha256"], "promoted_at": rec["at"],
                   "previous": best["sha256"] if best else None}
            tmp = self.best_p.with_name("best.json.part")
            tmp.write_text(json.dumps(new, indent=1))
            tmp.replace(self.best_p)
        self._log(rec)
        return rec

    def status(self) -> dict:
        h = self.history()
        files = sorted(p.name for p in (self.dir / "checkpoints").iterdir() if not p.name.endswith(".part"))
        return {"registry": self.cfg, "best": self.best(), "proposals": len(h),
                "verdicts": {v: sum(1 for r in h if r["verdict"] == v) for v in sorted({r["verdict"] for r in h})},
                "checkpoints_kept": len(files)}


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    try:
        if len(a) == 5 and a[0] == "init" and a[4] in ("higher", "lower"):
            fv = FrozenVal.load(Path(a[2]))
            r = Registry.init(Path(a[1]), fv.sha256, a[3], a[4] == "higher")
            print(json.dumps(r.status(), indent=1))
            return 0
        if len(a) >= 4 and a[0] == "propose":
            margin = float(a[a.index("--margin") + 1]) if "--margin" in a else 0.0
            rec = Registry(Path(a[1])).propose(Path(a[2]), json.loads(Path(a[3]).read_text()), margin)
            print(json.dumps(rec, indent=1))
            return 0 if rec["verdict"].startswith("PROMOTED") else 3
        if len(a) == 2 and a[0] == "status":
            print(json.dumps(Registry(Path(a[1])).status(), indent=1))
            return 0
    except PolicyRefused as e:
        print(f"TRAINING POLICY: refused: {e}")
        return 3
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
