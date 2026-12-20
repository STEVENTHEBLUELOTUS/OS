# Edon agentic 300: shadow-clone lifecycle (V9.10.3)

Code: `edon_studio/agentic/` (`roster.py`, `core.py`, `edon_agents.py`); tests: `edon_studio/tests/test_agentic_v9103.py`
(13). Run state of the first real run: scratchpad `agentic/run1219/` (not in the repo: workspaces hold untrusted
archive extracts).

## What Steven asked for (12-19 correction)

Sub-agents are **shadow clones, not persistent identities**: spawn with a scoped brief and a budget, work in an
isolated workspace, send heartbeats, finish by handing back a structured **data-transfer packet**, get merged, then
**dispel**. "300" is roster capacity; how many run at once is set by limits (quota), and the report must say designed
versus actually run.

## The lifecycle, as built

```
queue ──plan_wave──► brief.json + prompt.txt ──agent──► heartbeat.jsonl ──► packet.json
  ▲                     (workspace per instance)                               │
  │                                                                            ▼
  └── retry / proposed_tasks / QAG-24 resolve ◄── merge_wave ◄── collect (validate_packet)
                                                       │
                                                       └──► dispel: TOMBSTONE.json, id never reused
```

- **Roster**: 12 squads x 25 = 300 unique roles (MAP, LID, BLD, INT, CHR, OUT, ANM, MSY, TRN, QAG, REG, REL).
  An instance id is `ROLE.wN.hex6`; a dispelled id is refused forever (CLI exit 3).
- **Waves**: a wave is planned only when the previous one is merged; at most `max_concurrent` instances; the window
  budget (instances, minutes, dollars) pauses planning until the window ends, then resumes by itself.
- **Packets** (`edon.packet/1`): results with labels VERIFIED / CONTRADICTED / ARITHMETIC ONLY / UNVERIFIED
  (REPORTED) / NOT RUN / MISSING; every VERIFIED or CONTRADICTED result must cite evidence that is inside the
  instance's workspace and matches its SHA-256; files changed only inside the workspace.
- **Merge**: same value confirms; a higher label rank supersedes (measured 5 > arithmetic 3 > reported 2 > not run /
  missing 1); a lower one is kept as a weaker claim; equal rank with different values opens a conflict and queues a
  QAG-24 resolve task whose measured value settles it.
- **Failure**: an instance that ends without a valid packet is salvaged (every file it wrote hashed into the ledger,
  handed to the next attempt); an interruption by the usage limit is requeued without spending an attempt; two failed
  attempts quarantine the task and block its dependants.
- **Money**: a paid task needs Steven's approval, a cost cap and a balance check; spend over the cap is quarantined.
- **Council ingest**: Ezra's own grade and AgentGPT's relays go through the same validation and merge rules; relayed
  numbers enter as UNVERIFIED (REPORTED) and sit under any measured value as weaker claims.

## Designed versus run (12-19 to 12-20)

| | designed | run |
|---|---|---|
| roles | 300 | 6 spawned (QAG-09, OUT-02, CHR-09, TRN-21, BLD-19 in wave 1; TRN-02 and QAG-09 twice in wave 2) |
| instances | unbounded over time, 3 at once (limits) | 8 spawned: wave 1 five, all killed by the 5-hour usage limit (HTTP 429), salvaged (36 files) and requeued at no attempt cost; wave 2 three, all FINISHED and merged |
| packets merged | | 3 (103 results), plus 2 council ingests (Ezra 23 new + 6 confirmed; AgentGPT 10 new + 4 weaker than measured) |
| conflicts | QAG-24 resolver | 0 open: the one expected (building components 1,525 vs 1,528) is two weld definitions, ingested under a definition-specific key with the instance's own cross-check |
| dispelled | every instance | 8 of 8 |
| paid work | guarded | none ($0) |

## Scale, honestly

YoungPharaoh's registry (graded from bytes, wave 2) holds 201 intelligence agents (Edon + 200), 60,300 sub-agent
records (201 x 300) and 4,020 studio ids (201 x 20), with 20 studio kinds each holding five departments in the design
(video, voice, music, physics, image). **200 x 300 = 60,000 is a capacity of role assignments, not running agents.**
What runs at once is bounded by quota: this session's account ran 3 concurrent instances; at about 10-15 minutes per
instance a 5-hour window holds roughly 12 instances (the run's window budget), and the 5-hour limit ended wave 1.
Every instance is a temporary clone; none persists between waves.

## The pyramid as the orchestrator's map (YoungPharaohOS v2)

| chamber | role in the orchestrator | where |
|---|---|---|
| King's Chamber | the ledger and run state: the only place results live | `state.json` `ledger` |
| Grand Gallery | the merge path: collect, validate, merge | `collect`, `merge_wave` |
| Portcullis | the single ingress gate: nothing reaches the ledger without passing `validate_packet` | `collect`, `ingest` |
| Queen's Chamber | planning: the queue and the next wave | `plan_wave`, `_ready` |
| Ascending / descending passages | spawn (briefs out) and dispel (tombstones) | `_brief`, `_dispel` |
| Air shafts | liveness: heartbeats and the stall reaper | `heartbeat`, `reap` |
| Relieving chambers | load relief: the window budget's pause and auto-resume | `_window`, `paused_until` |
| Subterranean chamber | quarantine of failed tasks and over-budget spend | `QUARANTINED` |

In this code the Portcullis is a cut point: `_integrate` (the only writer of ledger results) is reached only from
`merge_wave` (packets already validated at `collect`) and `ingest` (validated first). The v2 builder's graph does not
have that property: its Grand Gallery to King's Chamber edge bypasses the Portcullis (wave-2 grade, check 22; the
instance wrote a patch and a failing-first test as a proposal for Sigma: 7,044 to 7,042 edges).

## Quota meter

A live meter of the Claude 5-hour and weekly windows cannot be read from inside a session; the run state records what
the orchestrator spends (instances, minutes, dollars per window) and the usage-limit interruptions it saw. Other
quotas enter as reported: AgentGPT's 12-19 9:43 PM snapshot (ChatGPT 13% of 5 hours and 86% weekly, Meshy 279
credits) is in the ledger as UNVERIFIED (REPORTED).
