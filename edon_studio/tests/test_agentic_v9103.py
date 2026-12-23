"""V9.10.3 Edon agentic 300: the roster, and the spawn -> transfer -> integrate -> dispel lifecycle (Steven 12-20)."""
import datetime as dt
import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from agentic import core, roster  # noqa: E402
from agentic.core import Limits, Orchestrator, Task  # noqa: E402


def _sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def finish(b, results=(), status="done", lessons=(), questions=(), cost=0.0, proposed=(), heartbeat=True):
    """What a real instance does at the end of its task: evidence files, a heartbeat, the packet."""
    ws = Path(b["workspace"])
    ev = ws / "artifacts" / "measure.json"
    ev.write_text(json.dumps({"results": list(results)}))
    if heartbeat:
        with open(ws / "heartbeat.jsonl", "a") as f:
            f.write(json.dumps({"t": core._now(), "step": "measured", "pct": 100}) + "\n")
    pk = {"schema": core.SCHEMA, "instance": b["instance"], "role": b["task"]["role"], "wave": b["wave"],
          "task": b["task"]["id"], "status": status, "started": core._now(), "finished": core._now(),
          "results": [{"key": k, "value": v, "label": lab, "evidence": ["artifacts/measure.json"]}
                      for k, v, lab in results],
          "evidence": [{"path": "artifacts/measure.json", "sha256": _sha(ev), "kind": "measurement"}],
          "files_changed": [], "decisions": [], "lessons": list(lessons), "memories": [],
          "open_questions": [{"for": w, "question": q} for w, q in questions], "failures": [],
          "proposed_tasks": list(proposed), "usage": {"minutes": 3, "tool_calls": 9, "cost_usd": cost}}
    (ws / "packet.json").write_text(json.dumps(pk))
    return pk


def tasks(n, role="QAG-09", **kw):
    return [Task(id=f"t{i}", role=role, goal=f"measure thing {i}", **kw) for i in range(n)]


def orch(tmp_path, **lim):
    return Orchestrator(tmp_path / "run", Limits(**lim))


def test_roster_is_300_roles_in_12_squads_of_25():
    # V9.10.5: the 12 original squads (300 roles) come first, unchanged; Steven's 12-20 lanes add 4 squads (400)
    r = [x for x in roster.roster() if x["squad"] in list(roster.SQUADS)[:12]]
    assert len(r) == 300 and len({x["id"] for x in r}) == 300 and len({x["title"] for x in r}) == 300
    assert len(roster.SQUADS) == 16 and all(len(t) == 25 for _, t in roster.SQUADS.values())
    for code in roster.SQUADS:
        sq = [x for x in roster.roster() if x["squad"] == code]
        assert sum(x["lead"] for x in sq) == 1 and sum(x["evidence_writer"] for x in sq) == 1
    with pytest.raises(KeyError):
        roster.role("XXX-01")


def test_a_wave_spawns_within_the_concurrency_limit_and_the_next_waits_for_the_merge(tmp_path):
    o = orch(tmp_path, max_concurrent=3)
    for t in tasks(7):
        o.add(t)
    wave, briefs, reason = o.plan_wave()
    assert (wave, len(briefs), reason) == (1, 3, "concurrency limit")
    assert len({b["workspace"] for b in briefs}) == 3
    for b in briefs:
        ws = Path(b["workspace"])
        assert (ws / "brief.json").exists() and "PACKET WRITTEN" in (ws / "prompt.txt").read_text()
    assert o.plan_wave()[1:] == ([], "the last wave is not merged yet")
    for i, b in enumerate(briefs):
        finish(b, [(f"k{i}", i, "VERIFIED")])
        assert o.collect(b["instance"])["state"] == "FINISHED"
    rep = o.merge_wave(1)
    assert len(rep["merged"]) == 3 and rep["new_results"] == 3 and len(rep["dispelled"]) == 3
    wave, briefs2, _ = o.plan_wave()
    assert wave == 2 and len(briefs2) == 3
    assert not {b["instance"] for b in briefs} & {b["instance"] for b in briefs2}


def test_packet_validation_catches_what_a_merge_must_not_trust(tmp_path):
    o = orch(tmp_path)
    o.add(tasks(1)[0])
    _, (b,), _ = o.plan_wave()
    ws = Path(b["workspace"])
    good = finish(b, [("a", 1, "VERIFIED")])
    assert core.validate_packet(good, ws, {"instance": b["instance"]}) == []
    bad = json.loads(json.dumps(good))
    bad["evidence"][0]["sha256"] = "0" * 64
    assert any("hash mismatch" in e for e in core.validate_packet(bad, ws))
    bad = json.loads(json.dumps(good))
    bad["evidence"] = [{"path": "../../outside.json", "sha256": "0" * 64}]
    errs = core.validate_packet(bad, ws)
    assert any("outside the workspace" in e for e in errs) and any("without verified evidence" in e for e in errs)
    bad = json.loads(json.dumps(good))
    bad["results"][0]["label"] = "PROBABLY"
    bad["files_changed"] = [{"path": "../../../repo_file.py"}]
    errs = core.validate_packet(bad, ws, {"instance": "someone-else"})
    assert any("label" in e for e in errs) and any("outside its workspace" in e for e in errs)
    assert any("instance" in e for e in errs)


def test_list_items_of_the_wrong_shape_are_refused_at_validation_not_crashed_on_at_merge(tmp_path):
    """Round 2: a relayed packet with plain-string questions passed validation and then crashed the integrate step
    (AttributeError: 'str' object has no attribute 'get'). Each list must hold the objects the packet format names."""
    o = orch(tmp_path)
    o.add(tasks(1)[0])
    _, (b,), _ = o.plan_wave()
    ws = Path(b["workspace"])
    good = finish(b, [("a", 1, "VERIFIED")])
    for field, item in (("open_questions", "who has the zip?"), ("decisions", "kept v4"),
                        ("failures", "timeout"), ("proposed_tasks", "measure more"), ("lessons", {"x": 1})):
        bad = json.loads(json.dumps(good))
        bad[field] = [item]
        errs = core.validate_packet(bad, ws)
        assert any(field in e for e in errs), (field, errs)
        with pytest.raises(ValueError):
            o.ingest("AgentGPT", bad, ws)
    assert o.ingest("AgentGPT", good, ws)["source"] == "AgentGPT"


def test_merge_dedupes_supersedes_reports_and_opens_a_conflict_for_equal_standing(tmp_path):
    o = orch(tmp_path)
    ag = tmp_path / "agentgpt"
    ag.mkdir()
    rep0 = o.ingest("AgentGPT", {"schema": core.SCHEMA, "instance": "AgentGPT", "role": "REG-02", "wave": 0,
                                 "task": "grade1219", "status": "done", "evidence": [], "files_changed": [],
                                 "lessons": [], "open_questions": [], "failures": [], "usage": {},
                                 "results": [{"key": "a", "value": 1, "label": "UNVERIFIED (REPORTED)"},
                                             {"key": "b", "value": 2, "label": "UNVERIFIED (REPORTED)"}]}, ag)
    assert rep0["new_results"] == 2
    with pytest.raises(KeyError):
        o.ingest("Somebody", {}, ag)
    o.add(Task(id="x", role="LID-02", goal="measure a, b, c"))
    o.add(Task(id="y", role="QAG-09", goal="measure b, c again"))
    _, (bx, by), _ = o.plan_wave()
    finish(bx, [("a", 1.0000000001, "VERIFIED"), ("c", 5, "VERIFIED")], lessons=["Water drapes the terrain."],
           questions=[("Steven", "Which licence?")])
    finish(by, [("b", 3, "VERIFIED"), ("c", 6, "VERIFIED")], lessons=["water drapes   the terrain."],
           questions=[("Steven", "which licence?")])
    for b in (bx, by):
        o.collect(b["instance"])
    rep = o.merge_wave(1)
    L = o.state["ledger"]["results"]
    assert rep["confirmed"] == 1 and L["a"]["label"] == "VERIFIED" and len(L["a"]["sources"]) == 2
    assert rep["superseded"] == 1 and L["b"]["value"] == 3 and L["b"]["superseded"][0]["value"] == 2
    assert rep["conflicts"] == 1 and L["c"]["conflict"] is True and L["c"]["value"] == 5
    assert rep["lessons_added"] == 1 and rep["questions_added"] == 1
    q = o.state["queue"]["resolve-conflict-1"]
    assert (q["role"], q["resolves"], q["priority"], q["status"]) == ("QAG-24", "c", 10, "QUEUED")
    # the resolver is spawned first in the next wave, sees the conflict, and settles it
    o.add(Task(id="z", role="MAP-02", goal="later work"))
    _, briefs, _ = o.plan_wave()
    assert briefs[0]["task"]["id"] == "resolve-conflict-1"
    assert briefs[0]["context"]["open_conflicts"][0]["values"] == [5, 6]
    finish(briefs[0], [("c", 6, "VERIFIED")])
    finish(briefs[1], [])
    for b in briefs:
        o.collect(b["instance"])
    rep2 = o.merge_wave(2)
    assert rep2["resolved"] == 1 and L["c"]["value"] == 6 and L["c"]["conflict"] is False
    assert o.state["ledger"]["conflicts"][0]["status"] == "resolved"


def test_a_dispelled_instance_is_refused_and_its_id_never_comes_back(tmp_path):
    o = orch(tmp_path)
    o.add(tasks(1)[0])
    _, (b,), _ = o.plan_wave()
    finish(b, [("a", 1, "VERIFIED")])
    o.collect(b["instance"])
    o.merge_wave(1)
    ws = Path(b["workspace"])
    assert json.loads((ws / "TOMBSTONE.json").read_text())["final_state"] == "FINISHED"
    for call in (o.heartbeat, o.collect):
        with pytest.raises(PermissionError):
            call(b["instance"])
    r = subprocess.run([sys.executable, "-I", str(ROOT / "agentic" / "edon_agents.py"), "collect",
                        str(tmp_path / "run"), b["instance"]], capture_output=True, text=True)
    assert r.returncode == 3 and "refused" in r.stdout
    assert len(o.state["used_ids"]) == len(set(o.state["used_ids"]))


def test_a_failed_task_is_retried_once_with_its_history_then_quarantined_and_dependants_blocked(tmp_path):
    o = orch(tmp_path)
    o.add(Task(id="a", role="TRN-21", goal="inventory"))
    o.add(Task(id="b", role="TRN-01", goal="plan from the inventory", deps=["a"]))
    _, (b1,), _ = o.plan_wave()
    assert b1["task"]["id"] == "a"
    o.collect(b1["instance"])                                   # no packet
    rep = o.merge_wave(1)
    assert rep["requeued"] == ["a"]
    _, (b2,), _ = o.plan_wave()
    assert b2["prior_attempts"][0]["instance"] == b1["instance"] and b2["prior_attempts"][0]["errors"] == ["no packet"]
    finish(b2, [("x", 1, "VERIFIED")], status="failed")
    assert o.collect(b2["instance"])["state"] == "FAILED"
    rep = o.merge_wave(2)
    assert rep["quarantined"] == ["a"] and rep["new_results"] == 1      # a failed run's data is still transferred
    assert o.status()["blocked"] == ["b"] and o.plan_wave()[1:] == ([], "no ready task")


def test_interrupted_instances_go_back_to_the_queue_without_spending_an_attempt(tmp_path):
    o = orch(tmp_path, max_attempts=1)
    o.add(tasks(1)[0])
    _, (b,), _ = o.plan_wave()
    assert o.reap(interrupted=True) == [(b["instance"], "INTERRUPTED")]
    rep = o.merge_wave(1)
    assert rep["requeued"] == ["t0"] and o.state["queue"]["t0"]["attempts"] == 0
    _, (b2,), _ = o.plan_wave()
    assert b2["prior_attempts"][0]["state"] == "INTERRUPTED"


def test_an_interrupted_instance_without_a_packet_hands_back_what_it_wrote(tmp_path):
    o = orch(tmp_path)
    o.add(tasks(1)[0])
    _, (b,), _ = o.plan_wave()
    ws = Path(b["workspace"])
    (ws / "artifacts" / "zip_members.json").write_text('{"members": 23}')
    (ws / "scripts").mkdir()
    (ws / "scripts" / "measure.py").write_text("print(1)\n")
    o.reap(interrupted=True)
    rep = o.merge_wave(1)
    assert rep["salvaged_files"] == 2
    ev = o.state["ledger"]["evidence"]
    assert ev[f"{b['instance']}/artifacts/zip_members.json"] == _sha(ws / "artifacts" / "zip_members.json")
    assert o.state["ledger"]["results"] == {}                     # salvage claims nothing
    _, (b2,), _ = o.plan_wave()
    assert {f["path"] for f in b2["prior_attempts"][0]["salvaged"]} == {"artifacts/zip_members.json",
                                                                       "scripts/measure.py"}


def test_a_stalled_instance_is_reaped_and_a_live_one_is_not(tmp_path):
    o = orch(tmp_path, stale_minutes=30)
    for t in tasks(2):
        o.add(t)
    _, (b0, b1), _ = o.plan_wave()
    now = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=40)
    with open(Path(b1["workspace"]) / "heartbeat.jsonl", "w") as f:
        f.write(json.dumps({"t": (now - dt.timedelta(minutes=5)).isoformat(), "step": "working", "pct": 50}) + "\n")
    assert o.reap(now) == [(b0["instance"], "FAILED")]
    assert o.state["instances"][b1["instance"]]["state"] == "RUNNING"


def test_paid_work_needs_steven_a_cap_and_a_balance_check_and_overspend_is_quarantined(tmp_path):
    o = orch(tmp_path)
    o.add(Task(id="meshy", role="MSY-14", goal="run a Meshy rig job", paid=True, cost_cap_usd=2.0))
    o.add(Task(id="free", role="QAG-09", goal="measure"))
    _, briefs, _ = o.plan_wave()
    assert [b["task"]["id"] for b in briefs] == ["free"]
    assert o.state["queue"]["meshy"]["status"] == "QUARANTINED"
    assert o.state["ledger"]["failures"][0]["signature"] == "cost-guard"
    finish(briefs[0], [("a", 1, "VERIFIED")], cost=0.5)          # an unpaid task that spent money
    o.collect(briefs[0]["instance"])
    rep = o.merge_wave(1)
    assert rep["quarantined"] == ["free"] and o.state["ledger"]["open_questions"][-1]["for"] == "Steven"
    o2 = Orchestrator(tmp_path / "run2", Limits(paid_jobs_allowed=True, window_cost_usd_budget=5.0))
    o2.add(Task(id="ok", role="MSY-14", goal="approved rig job", paid=True, cost_cap_usd=2.0,
                balance_checked=True, approved_by_steven=True))
    assert len(o2.plan_wave()[1]) == 1


def test_a_spent_window_pauses_spawning_and_resumes_by_itself_when_it_turns(tmp_path):
    o = orch(tmp_path, window_instance_budget=2, window_hours=5)
    for t in tasks(3):
        o.add(t)
    t0 = dt.datetime.now(dt.timezone.utc)
    _, briefs, reason = o.plan_wave(t0)
    assert len(briefs) == 2 and reason.startswith("window budget spent")
    for b in briefs:
        finish(b, [])
        o.collect(b["instance"])
    o.merge_wave(1)
    assert o.plan_wave(t0 + dt.timedelta(hours=1))[2].startswith("paused until")
    _, briefs, _ = o.plan_wave(t0 + dt.timedelta(hours=5, minutes=1))
    assert [b["task"]["id"] for b in briefs] == ["t2"] and len(o.state["windows"]) == 2


def test_proposed_tasks_seed_the_next_wave_and_paid_ones_go_to_steven(tmp_path):
    o = orch(tmp_path)
    o.add(Task(id="lead", role="MAP-01", goal="plan the map squad's next wave"))
    _, (b,), _ = o.plan_wave()
    finish(b, [], proposed=[{"role": "MAP-09", "goal": "grade the road strips"},
                            {"role": "NOPE-01", "goal": "x"},
                            {"role": "MSY-14", "goal": "Meshy rig job", "paid": True}])
    o.collect(b["instance"])
    rep = o.merge_wave(1)
    assert rep["proposals_queued"] == ["lead.next1"] and len(rep["proposals_refused"]) == 2
    assert o.state["queue"]["lead.next1"]["origin"] == b["instance"]
    assert any(q["for"] == "Steven" and "paid" in q["question"] for q in o.state["ledger"]["open_questions"])


def test_cli_lists_the_roster_and_reports_status(tmp_path):
    cli = [sys.executable, "-I", str(ROOT / "agentic" / "edon_agents.py")]
    r = subprocess.run(cli + ["roster"], capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip().splitlines()[-1] == "400 roles"
    (tmp_path / "t.json").write_text(json.dumps([{"id": "a", "role": "LID-07", "goal": "georeference"}]))
    r = subprocess.run(cli + ["add", str(tmp_path / "run"), str(tmp_path / "t.json")], capture_output=True, text=True)
    assert r.returncode == 0 and json.loads(r.stdout)["tasks"]["QUEUED"] == 1
    (tmp_path / "bad.json").write_text(json.dumps([{"id": "b", "role": "ZZZ-01", "goal": "x"}]))
    r = subprocess.run(cli + ["add", str(tmp_path / "run"), str(tmp_path / "bad.json")], capture_output=True, text=True)
    assert r.returncode == 3
    r = subprocess.run(cli + ["spawn", str(tmp_path / "run")], capture_output=True, text=True)
    assert r.returncode == 0 and len(json.loads(r.stdout)["spawned"]) == 1
