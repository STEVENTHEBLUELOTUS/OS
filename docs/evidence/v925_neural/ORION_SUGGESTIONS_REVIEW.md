# Review of Orion's MCP / CLAUDE.md / P1-gate suggestions (2026-12-08)

Checked against public package registries, the real PR Flag files and this container. Nothing below
was installed into the user's machine.

## Packages
| Suggested | Result |
| --- | --- |
| `uvx blender-mcp` | Exists on PyPI (2.0.0, renamed `mcp-for-blender`). It drives Blender through a Blender add-on; `blender --background --python-expr "import bpy"` neither installs nor starts that add-on, so it gives the MCP nothing to connect to. |
| `npx @coding-solo/godot-mcp` | Exists on npm (0.1.1). |
| `npx @meshy/mcp-server` | **Does not exist** (npm 404). |
| `npx @anthropic-ai/unreal-mcp` | **Does not exist** (npm 404). |

## Safety
- `claude --dangerously-skip-permissions` turns off every confirmation on a machine that holds
  Meshy and other API keys and personal files. Prefer a permission allowlist for the specific
  commands the pipeline needs.
- `claude mcp add meshy --env MESHY_API_KEY="..."` stores the key in plain text in Claude's config,
  and an MCP that can start Meshy jobs spends credits. CLAUDE.md: no paid API jobs without a cost cap.

## `edon_p1_gate_and_fix.py` (as written)
- Treats Backflip_Jump "compression" as keyframe spacing / quaternion sign flips. The V9.2.2 flag is
  **mesh edge compression** in the deformation screen, so this gate measures the wrong thing.
- Its root-motion "fix" zeroes pelvis X/Z on `*_inplace` clips. That edits preserved source motion
  and would break the 19/19 source-motion equivalence. `Backflip_Jump_inplace`, which it names,
  does not exist in the PR Flag (19 clips, checked).
- Assumes 30 finger joints; the canonical 65-joint skeleton has 40 (`index_01_l` ... `thumb_04_leaf_r`).
- The 43-clip check only compares names; adapting and screening each clip is the actual work.

## `blender_visual_review.py`
Good idea, wrong renderer for headless machines: EEVEE and Workbench both abort here
(`libEGL.so.1` missing, no OpenGL). Cycles on CPU works with denoising disabled
(this Blender 4.0.2 build has no OpenImageDenoiser).
