"""Edon agentic 300 CLI (V9.10.3). Run from edon_studio/:

  python3 -I agentic/edon_agents.py roster [--squad LID] [--json]
  python3 -I agentic/edon_agents.py add RUN_DIR TASKS.json        # [{"id","role","goal",...}, ...]
  python3 -I agentic/edon_agents.py spawn RUN_DIR                  # next wave: briefs + prompt.txt per instance
  python3 -I agentic/edon_agents.py prompt RUN_DIR INSTANCE        # the prompt an agent is started with
  python3 -I agentic/edon_agents.py heartbeat RUN_DIR INSTANCE
  python3 -I agentic/edon_agents.py collect RUN_DIR INSTANCE       # validate its packet: FINISHED / FAILED
  python3 -I agentic/edon_agents.py reap RUN_DIR [--interrupted]   # stalled (or usage-window-interrupted) instances
  python3 -I agentic/edon_agents.py merge RUN_DIR WAVE             # integrate, retry/quarantine, dispel
  python3 -I agentic/edon_agents.py ingest RUN_DIR SOURCE PACKET.json WORKSPACE   # a council member's packet
  python3 -I agentic/edon_agents.py ledger RUN_DIR [PREFIX]
  python3 -I agentic/edon_agents.py status RUN_DIR
  python3 -I agentic/edon_agents.py limits RUN_DIR [max_concurrent=3 window_instance_budget=12 ...]

The tool plans, validates and merges; the instances themselves are started by whatever can run an agent (here, the
Claude Code Agent tool with prompt.txt as its prompt). Exit codes: 0 ok, 2 usage, 3 refused (dispelled or unknown
instance, invalid packet at collect, unknown role, a source not on the council).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agentic import core, roster  # noqa: E402


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if not a:
        print(__doc__)
        return 2
    cmd = a[0]
    try:
        if cmd == "roster":
            r = roster.roster()
            if "--squad" in a:
                r = [x for x in r if x["squad"] == a[a.index("--squad") + 1]]
            if "--json" in a:
                print(json.dumps(r, indent=1))
            else:
                for x in r:
                    print(f"{x['id']}  {x['squad_name']:<11} {x['title']}")
                print(f"{len(r)} roles")
            return 0
        if len(a) < 2:
            print(__doc__)
            return 2
        o = core.Orchestrator(Path(a[1]))
        if cmd == "add" and len(a) >= 3:
            for t in json.loads(Path(a[2]).read_text()):
                o.add(core.Task(**t))
            o.save()
            print(json.dumps(o.status(), indent=1))
            return 0
        if cmd == "spawn":
            wave, briefs, reason = o.plan_wave()
            print(json.dumps({"wave": wave, "reason": reason, "spawned": [
                {"instance": b["instance"], "task": b["task"]["id"], "prompt": str(Path(b["workspace"]) / "prompt.txt")}
                for b in briefs]}, indent=1))
            return 0
        if cmd == "prompt" and len(a) >= 3:
            v = o.state["instances"][a[2]]
            print((Path(v["workspace"]) / "prompt.txt").read_text())
            return 0
        if cmd == "heartbeat" and len(a) >= 3:
            lines = o.heartbeat(a[2])
            o.save()
            print(json.dumps(lines[-1] if lines else None))
            return 0
        if cmd == "collect" and len(a) >= 3:
            v = o.collect(a[2])
            print(json.dumps({"instance": a[2], "state": v["state"], "errors": v.get("errors", [])}, indent=1))
            return 0 if v["state"] == "FINISHED" else 3
        if cmd == "reap":
            print(json.dumps(o.reap(interrupted="--interrupted" in a), indent=1))
            return 0
        if cmd == "merge" and len(a) >= 3:
            print(json.dumps(o.merge_wave(int(a[2])), indent=1))
            return 0
        if cmd == "ingest" and len(a) >= 5:
            print(json.dumps(o.ingest(a[2], json.loads(Path(a[3]).read_text()), Path(a[4])), indent=1))
            return 0
        if cmd == "ledger":
            pre = a[2] if len(a) >= 3 else ""
            L = o.state["ledger"]
            print(json.dumps({k: v for k, v in L["results"].items() if k.startswith(pre)}, indent=1))
            return 0
        if cmd == "status":
            print(json.dumps(o.status(), indent=1))
            return 0
        if cmd == "limits":
            cur = core.asdict(o.limits)
            for kv in a[2:]:
                k, _, v = kv.partition("=")
                if k not in cur:
                    raise KeyError(f"no limit {k!r}")
                cur[k] = (v.lower() == "true") if isinstance(cur[k], bool) else type(cur[k])(v)
            o.limits = core.Limits(**cur)
            o.save()
            print(json.dumps(cur, indent=1))
            return 0
    except (PermissionError, KeyError, ValueError, TypeError) as e:
        print(f"EDON AGENTS: refused: {e}")
        return 3
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
