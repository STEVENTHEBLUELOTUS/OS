"""V9.10.3 training policy (Steven 12-19): all four source types may train, every row labelled by the registry,
validation frozen and real-only by whole group, promotion only on measured improvement, a regression never replaces
the best and no checkpoint file is ever overwritten."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import training_policy as tp  # noqa: E402

REG = {"usgs": {"type": "real"}, "cloth3d": {"type": "synthetic"}, "ipc": {"type": "simulated"},
       "scan+gen": {"type": "integrated"}}


def _rows(n_groups=20, per=3):
    rows = []
    for g in range(n_groups):
        for k in range(per):
            rows.append({"id": f"r{g}_{k}", "source_id": "usgs", "group_id": f"g{g}"})
        rows.append({"id": f"s{g}", "source_id": ["cloth3d", "ipc", "scan+gen"][g % 3], "group_id": f"g{g}"})
    return rows


def test_label_registry_governs():
    out = tp.label(_rows(), REG)
    assert tp.counts_by_source(out) == {"real": 60, "synthetic": 7, "simulated": 7, "integrated": 6}
    with pytest.raises(tp.PolicyRefused, match="states 'real', the registry says 'synthetic'"):
        tp.label([{"id": "x", "source_id": "cloth3d", "group_id": "g", "source_type": "real"}], REG)
    with pytest.raises(tp.PolicyRefused, match="not in the registry"):
        tp.label([{"id": "x", "source_id": "scraped", "group_id": "g"}], REG)
    with pytest.raises(tp.PolicyRefused, match="no group_id"):
        tp.label([{"id": "x", "source_id": "usgs", "group_id": ""}], REG)
    with pytest.raises(tp.PolicyRefused, match="missing or repeated"):
        tp.label([{"id": "x", "source_id": "usgs", "group_id": "a"}, {"id": "x", "source_id": "usgs", "group_id": "b"}], REG)
    with pytest.raises(tp.PolicyRefused, match="is not one of"):
        tp.label([], {"bad": {"type": "made-up"}})


def test_frozen_val_is_real_only_whole_groups_and_frozen(tmp_path):
    rows = tp.label(_rows(), REG)
    fv = tp.FrozenVal.freeze(rows, tmp_path / "val.json", fraction=0.2)
    train, val, dropped = fv.split(rows)
    assert val and all(r["source_type"] == "real" for r in val)
    vg = {r["group_id"] for r in val}
    assert not vg & {r["group_id"] for r in train}                     # no group straddles train and val
    assert all(r["group_id"] in vg and r["source_type"] != "real" for r in dropped)   # val groups' variants never train
    assert len(train) + len(val) + len(dropped) == len(rows)
    assert {r["source_type"] for r in train} == {"real", "synthetic", "simulated", "integrated"}   # all four train
    with pytest.raises(tp.PolicyRefused, match="never overwritten"):
        tp.FrozenVal.freeze(rows, tmp_path / "val.json")
    again = tp.FrozenVal.load(tmp_path / "val.json")
    assert again.sha256 == fv.sha256 and again.split(rows)[1] == val


def test_frozen_val_refuses_changed_data(tmp_path):
    rows = tp.label(_rows(), REG)
    fv = tp.FrozenVal.freeze(rows, tmp_path / "val.json", fraction=0.2)
    vid = sorted(fv.rows)[0]
    with pytest.raises(tp.PolicyRefused, match="missing from the data"):
        fv.split([r for r in rows if r["id"] != vid])
    turned = [dict(r, source_type="synthetic") if r["id"] == vid else r for r in rows]
    with pytest.raises(tp.PolicyRefused, match="validation stays real-only"):
        fv.split(turned)
    moved = [dict(r, group_id="elsewhere") if r["id"] == vid else r for r in rows]
    with pytest.raises(tp.PolicyRefused, match="outside the frozen val groups"):
        fv.split(moved)
    m = json.loads((tmp_path / "val.json").read_text())
    m["rows"] = m["rows"][1:]
    (tmp_path / "edited.json").write_text(json.dumps(m))
    with pytest.raises(tp.PolicyRefused, match="edited after freezing"):
        tp.FrozenVal.load(tmp_path / "edited.json")


def test_frozen_val_needs_real_rows_and_something_left_to_train(tmp_path):
    synth = tp.label([{"id": "a", "source_id": "cloth3d", "group_id": "g"}], REG)
    with pytest.raises(tp.PolicyRefused, match="real-only"):
        tp.FrozenVal.freeze(synth, tmp_path / "v.json")
    one = tp.label([{"id": "a", "source_id": "usgs", "group_id": "g"}], REG)
    with pytest.raises(tp.PolicyRefused, match="nothing real left"):
        tp.FrozenVal.freeze(one, tmp_path / "v.json")


def _ck(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data)
    return p


def test_registry_promotes_only_on_improvement(tmp_path):
    rows = tp.label(_rows(), REG)
    fv = tp.FrozenVal.freeze(rows, tmp_path / "val.json", fraction=0.2)
    reg = tp.Registry.init(tmp_path / "reg", fv.sha256, "top4", True)
    m = {"metric": "top4", "val_manifest_sha256": fv.sha256, "n_val": 12}
    a = reg.propose(_ck(tmp_path, "a.npz", b"A"), {**m, "value": 0.930, "run_id": "a"})
    assert a["verdict"] == "PROMOTED_BASELINE"
    b = reg.propose(_ck(tmp_path, "b.npz", b"B"), {**m, "value": 0.94367, "run_id": "b"})
    assert b["verdict"] == "PROMOTED"
    best_before = (tmp_path / "reg" / "best.json").read_bytes()
    c = reg.propose(_ck(tmp_path, "c.npz", b"C"), {**m, "value": 0.94352, "run_id": "c"})   # a V14-style regression
    assert c["verdict"] == "REJECTED_REGRESSION" and (tmp_path / "reg" / "best.json").read_bytes() == best_before
    d = reg.propose(_ck(tmp_path, "d.npz", b"D"), {**m, "value": 0.94367, "run_id": "d"})
    assert d["verdict"] == "REJECTED_TIE"
    e = reg.propose(_ck(tmp_path, "e.npz", b"E"), {**m, "value": 0.9440, "run_id": "e"}, margin=0.001)
    assert e["verdict"] == "REJECTED_TIE"                                 # inside the margin: not an improvement
    assert reg.best()["run_id"] == "b" and reg.best()["previous"] == a["sha256"]
    kept = sorted(p.read_bytes() for p in (tmp_path / "reg" / "checkpoints").iterdir())
    assert kept == [b"A", b"B", b"C", b"D", b"E"]                         # nothing overwritten or deleted
    assert [r["verdict"] for r in reg.history()] == ["PROMOTED_BASELINE", "PROMOTED", "REJECTED_REGRESSION",
                                                     "REJECTED_TIE", "REJECTED_TIE"]


def test_registry_refuses_other_val_sets_and_metrics(tmp_path):
    reg = tp.Registry.init(tmp_path / "reg", "f" * 64, "loss", False)
    ck = _ck(tmp_path, "a.pt", b"A")
    assert reg.propose(ck, {"metric": "loss", "value": 0.1, "val_manifest_sha256": "0" * 64})["verdict"] == "REFUSED_VAL_MISMATCH"
    assert reg.propose(ck, {"metric": "top4", "value": 0.1, "val_manifest_sha256": "f" * 64})["verdict"] == "REFUSED_METRIC_MISMATCH"
    assert reg.propose(ck, {"metric": "loss", "value": None, "val_manifest_sha256": "f" * 64})["verdict"] == "REFUSED_NO_MEASUREMENT"
    assert reg.best() is None and not any((tmp_path / "reg" / "checkpoints").iterdir())
    assert reg.propose(ck, {"metric": "loss", "value": 0.2, "val_manifest_sha256": "f" * 64})["verdict"] == "PROMOTED_BASELINE"
    assert reg.propose(_ck(tmp_path, "b.pt", b"B"), {"metric": "loss", "value": 0.19, "val_manifest_sha256": "f" * 64})["verdict"] == "PROMOTED"
    assert reg.propose(_ck(tmp_path, "c.pt", b"C"), {"metric": "loss", "value": 0.25, "val_manifest_sha256": "f" * 64})["verdict"] == "REJECTED_REGRESSION"
    with pytest.raises(tp.PolicyRefused, match="already there"):
        tp.Registry.init(tmp_path / "reg", "f" * 64, "loss", False)


def test_cli(tmp_path, capsys):
    rows = tp.label(_rows(), REG)
    tp.FrozenVal.freeze(rows, tmp_path / "val.json", fraction=0.2)
    assert tp.main(["init", str(tmp_path / "reg"), str(tmp_path / "val.json"), "top4", "higher"]) == 0
    sha = tp.FrozenVal.load(tmp_path / "val.json").sha256
    (tmp_path / "m.json").write_text(json.dumps({"metric": "top4", "value": 0.9, "val_manifest_sha256": sha}))
    assert tp.main(["propose", str(tmp_path / "reg"), str(_ck(tmp_path, "a.npz", b"A")), str(tmp_path / "m.json")]) == 0
    assert tp.main(["propose", str(tmp_path / "reg"), str(_ck(tmp_path, "b.npz", b"B")), str(tmp_path / "m.json")]) == 3
    assert tp.main(["status", str(tmp_path / "reg")]) == 0
    assert tp.main(["status", str(tmp_path / "nothing")]) == 3
    assert tp.main([]) == 2
