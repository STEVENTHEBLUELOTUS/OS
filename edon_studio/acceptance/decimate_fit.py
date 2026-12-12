"""Fit a character to a budget, raising the budget only as far as it must (V9.4, Steven 2026-12-12: "we have a
200,000,000 triangle max budget for now so we can do whatever we need to do to fit them all").

python3 -I acceptance/decimate_fit.py STATIC.glb OUT.glb REPORT.json --budget 2400 [--step 1.1] [--max-factor 4]

Runs the Fix #11 decimator (acceptance/blender_region_decimate.py) at the requested budget. If the build is not a
PASS, the budget is raised and the build repeated: to the plan's required budget when the planner states one
(INFEASIBLE), otherwise by --step (a shape or floor FAIL), until a PASS or --max-factor times the request. Every gate
applies at every budget; nothing is lowered. REPORT.json is the passing build's report plus requested_budget,
fitted_budget and every attempt. Exit 0 on a PASS at any budget, 3 otherwise.
"""
import json
import math
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def run(src, out, rep, budget, timeout=3000):
    r = subprocess.run(["blender", "-b", "--factory-startup", "--python", f"{HERE}/blender_region_decimate.py", "--",
                        src, out, rep, "--budget", str(budget)], capture_output=True, text=True, timeout=timeout)
    report = json.load(open(rep)) if os.path.exists(rep) else {"result": f"no report (exit {r.returncode})"}
    return r.returncode, report


def next_budget(budget, report, step):
    raised = int(math.ceil(budget * step))
    need = (report.get("plan") or {}).get("required_budget")
    if report.get("result") == "INFEASIBLE" and need:
        return max(raised, int(need) + 2)     # the plan's own requirement, plus the face-landing slack
    return raised


def main(argv):
    src, out, rep = argv[0], argv[1], argv[2]
    opts = argv[3:]
    budget = int(opts[opts.index("--budget") + 1])
    step = float(opts[opts.index("--step") + 1]) if "--step" in opts else 1.1
    max_factor = float(opts[opts.index("--max-factor") + 1]) if "--max-factor" in opts else 4.0
    requested, attempts, report = budget, [], {}
    while budget <= max_factor * requested:
        code, report = run(src, out, rep, budget)
        gates = report.get("gates") or {}
        attempts.append({"budget": budget, "result": report.get("result"),
                         "failed_gates": [g for g, ok in gates.items() if not ok],
                         "required_budget": (report.get("plan") or {}).get("required_budget")})
        if code == 0 and report.get("result") == "PASS":
            break
        if os.path.exists(out):
            os.remove(out)
        budget = next_budget(budget, report, step)
    passed = report.get("result") == "PASS"
    report.update({"requested_budget": requested, "fitted_budget": budget if passed else None,
                   "over_request": (budget - requested) if passed else None, "fit_attempts": attempts})
    json.dump(report, open(rep, "w"), indent=1, default=str)
    print("FIT", report.get("result"), "requested", requested, "fitted", report["fitted_budget"],
          "attempts", len(attempts))
    return 0 if passed else 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
