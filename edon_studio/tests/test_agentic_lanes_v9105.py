"""V9.10.5 (Round 3): Steven's 12-20 lanes in the swarm roster: sound, physics, gameplay and editor tools.

Steven (12-20) added focus lanes (SFX, physics, gameplay mechanics) and a Map Maker / Character Maker prototype with
editor controls; the V9.10.3 roster had no squad whose instances could take them. Four squads of 25 roles join the
12 original squads, which stay exactly as they were (ids, titles, order). Failing-first: V9.10.4's roster has 300
roles and no SFX / PHY / GMP / EDT squad.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from agentic import roster  # noqa: E402

ORIGINAL = ["MAP", "LID", "BLD", "INT", "CHR", "OUT", "ANM", "MSY", "TRN", "QAG", "REG", "REL"]
NEW = {"SFX": "sound", "PHY": "physics", "GMP": "gameplay", "EDT": "editor tools"}


def test_four_new_squads_of_25_with_a_lead_and_an_evidence_writer():
    r = roster.roster()
    assert len(r) == 400 and len({x["id"] for x in r}) == 400 and len({x["title"] for x in r}) == 400
    for code, name in NEW.items():
        sq = [x for x in r if x["squad"] == code]
        assert len(sq) == 25 and sq[0]["lead"] and sq[0]["title"] == f"Squad lead ({name})"
        assert sq[-1]["evidence_writer"] and sum(x["lead"] for x in sq) == 1
        assert sq[0]["squad_name"] == name and sq[0]["propose_scope"], code


def test_the_original_300_roles_are_unchanged_and_first():
    r = roster.roster()
    assert list(roster.SQUADS)[:12] == ORIGINAL
    first = r[:300]
    assert {x["squad"] for x in first} == set(ORIGINAL)
    assert first[0]["id"] == "MAP-01" and first[0]["title"] == "Squad lead (map)"
    assert first[-1]["id"] == "REL-25" and first[-1]["title"] == "Release evidence writer"


def test_new_roles_propose_only_inside_their_scopes():
    assert roster.role("SFX-02")["title"] == "Footstep foley maker"
    assert "edon_studio/sfx/" in roster.role("SFX-02")["propose_scope"]
    assert "edon_studio/map_maker/godot/" in roster.role("GMP-06")["propose_scope"]
    assert roster.role("GMP-06")["title"] == "Parkour tier designer"
    assert "edon_studio/acceptance/" in roster.role("PHY-02")["propose_scope"]
    assert roster.role("EDT-02")["title"] == "Fly-camera builder"
    with pytest.raises(KeyError):
        roster.role("SFX-26")


def test_cli_counts_400_roles():
    r = subprocess.run([sys.executable, "-I", str(ROOT / "agentic" / "edon_agents.py"), "roster", "--squad", "SFX"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and "SFX-25" in r.stdout
    r = subprocess.run([sys.executable, "-I", str(ROOT / "agentic" / "edon_agents.py"), "roster"],
                       capture_output=True, text=True)
    assert r.returncode == 0 and r.stdout.strip().splitlines()[-1] == "400 roles"


def test_a_merge_after_the_window_closed_charges_the_window_the_wave_was_spawned_in(tmp_path):
    """Round 2's defect: wave 4 was merged after its window had closed; the merge opened a new window and charged the
    wave's minutes there, so the spawn window read low and a window nobody spawned in read used."""
    import datetime as dt
    from agentic.core import Limits, Orchestrator, Task
    from test_agentic_v9103 import finish
    o = Orchestrator(tmp_path / "run", Limits(window_hours=5))
    for i in range(2):
        o.add(Task(id=f"t{i}", role="QAG-09", goal=f"measure thing {i}"))
    t0 = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=6)      # its window ended an hour ago
    _, briefs, _ = o.plan_wave(t0)
    assert len(briefs) == 2
    for b in briefs:
        finish(b, [])                                                     # each packet reports 3 minutes
        o.collect(b["instance"])
    o.merge_wave(1)
    w = o.state["windows"]
    assert len(w) == 1, "a merge is not a spawn: it must not open a usage window"
    assert w[0]["minutes_used"] == 6.0 and w[0]["instances"] == 2


def test_a_merge_inside_the_window_still_charges_it(tmp_path):
    from agentic.core import Limits, Orchestrator, Task
    from test_agentic_v9103 import finish
    o = Orchestrator(tmp_path / "run", Limits(window_hours=5))
    o.add(Task(id="t0", role="QAG-09", goal="measure thing 0"))
    _, (b,), _ = o.plan_wave()
    finish(b, [], cost=0.0)
    o.collect(b["instance"])
    o.merge_wave(1)
    assert len(o.state["windows"]) == 1 and o.state["windows"][0]["minutes_used"] == 3.0
