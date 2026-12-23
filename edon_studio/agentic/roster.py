"""The Edon agentic roster: 400 named roles in 16 squads of 25 (V9.10.3: the first 300 in 12 squads; V9.10.5 adds
Steven's 12-20 lanes: sound, physics, gameplay and editor tools; the 300 are unchanged and listed first).

A role is a template, not a standing agent. An instance is spawned from a role for one task, works in its own
workspace, hands back a data-transfer packet and is dispelled (see core.py). 300 is the roster's capacity across
squads and waves; how many run at once is set by the limits in core.Limits, never by the roster size.
Each squad's first role is its lead (plans the squad's tasks for the next wave); its last writes the evidence.
"""
from __future__ import annotations

SQUADS = {
    "MAP": ("map", [
        "Squad lead (map)", "Anchor placer", "Plate trimmer", "Street-dump reader", "Water clipper",
        "Coastline checker", "Island photo registrar", "Relief sampler", "Road-strip grader", "Streamer tuner",
        "Slice-budget timer", "Tile stitcher", "Projection checker", "Mipmap auditor", "Street-life keeper",
        "Exclusive-pair checker", "Frame-budget profiler", "Phone-view checker", "Desktop-view checker",
        "Shot director (map)", "Map provenance clerk", "OSM licence checker", "NAIP/3DEP licence checker",
        "Map regression runner", "Map evidence writer"]),
    "LID": ("lidar", [
        "Squad lead (lidar)", "Tile intake", "Archive safety checker", "GLB validator (lidar)", "Terrain grid reader",
        "Datum checker", "Georeference matcher", "Orientation checker", "Scale checker", "Water-gap measurer",
        "Building component counter", "Height quantisation auditor", "Tree proxy counter", "Road coverage measurer",
        "Path coverage measurer", "Bridge checker", "Canopy checker", "Tile overlap checker", "Stats-file reconciler",
        "Training-row auditor (lidar)", "Leakage checker (lidar)", "Licence tracer", "Quarantine keeper (lidar)",
        "Street-grade sampler", "Lidar evidence writer"]),
    "BLD": ("buildings", [
        "Squad lead (buildings)", "Footprint reader", "Wall winder", "Atlas-cell cutter", "Roof flipper",
        "Parapet builder", "Door placer", "Sign placer", "Collision chunker", "Wall LOD builder",
        "Facade band painter", "Height source checker", "Building-level counter", "Material duplicator",
        "Cull-mode checker", "UV strip measurer", "Overlap checker (buildings)", "Street-face finder",
        "Door apron painter", "Exterior profiler", "Exterior regression runner", "Exterior shot director",
        "Building provenance clerk", "Exterior spec writer", "Buildings evidence writer"]),
    "INT": ("interiors", [
        "Squad lead (interiors)", "Cell builder", "Portal wirer", "Fade tuner", "Camera-environment swapper",
        "Stair builder", "Lighting checker", "Near-white gate keeper", "Overlap checker (interiors)",
        "Camera-clip checker", "Walk-in tester", "Door-portal sizer", "Furniture placer",
        "Interior collision checker", "Room-count planner", "Every-door wirer", "Interior LOD checker",
        "Transition timer", "Interior shot director", "Interior profiler", "Interior streaming checker",
        "Interior regression runner", "Interior spec writer", "Interior provenance clerk",
        "Interiors evidence writer"]),
    "CHR": ("characters", [
        "Squad lead (characters)", "Character intake", "Static extractor", "Rig fitter", "Bone-heat solver",
        "Top-4 smoother", "Finger donor", "Pinky-weight checker", "Shoulder crease auditor", "Back crease auditor",
        "Arm crease auditor", "Knee/ankle blender", "Decimator", "Face-core keeper", "White-triangle counter",
        "Texture capper", "Mipmap/NEAREST checker", "Capsule fitter", "LOD prober", "Identity locker",
        "Cast budget clerk", "Character regression runner", "Character shot director",
        "Character provenance clerk", "Characters evidence writer"]),
    "OUT": ("outfits", [
        "Squad lead (outfits)", "Outfit intake", "Bind-frame matcher", "Garment splitter", "Vertex-colour baker",
        "Garment skinner", "Poke-through checker", "Hem checker", "Knee-ring checker", "Body-face culler",
        "Accessory binder", "Watch/wrist checker", "Hair-scalp checker", "Shoe-fit checker", "Layering checker",
        "Garment budget clerk", "Garment decimator", "Swatch maker", "Variant maker", "Name gate keeper",
        "Fabric texture capper", "Outfit regression runner", "Outfit shot director", "Outfit provenance clerk",
        "Outfits evidence writer"]),
    "ANM": ("animation", [
        "Squad lead (animation)", "Clip inventory clerk", "Clip sampler", "Loop checker", "Root-motion checker",
        "Foot-slide measurer", "Foot locker", "Jump checker", "Ride seat placer", "Swim waterline placer",
        "Transition checker", "Retargeter (Mixamo)", "Retargeter (SmartRig)", "Joint mapper", "Pose-hold checker",
        "Joint-limit checker", "Fluidity auditor", "Godot playback comparer", "FPS/import checker",
        "Fight choreographer", "Sport clip maker", "Cutscene planner", "Animation regression runner",
        "Animation provenance clerk", "Animation evidence writer"]),
    "MSY": ("meshy", [
        "Squad lead (Meshy)", "Provider adapter keeper", "Model-version pinner", "Retirement-date watcher",
        "Cost-cap guard", "Balance checker", "Task cache keeper", "Bundle unwrapper", "FBX probe runner",
        "OBJ counter", "Texture extractor", "SmartRig intake", "Clip intake", "Rig-map runner",
        "Locomotion gate runner", "Generation spec writer", "Prompt librarian", "Re-generation planner",
        "Key-file guard", "Provider-independence auditor", "Other-provider adapter checker",
        "Meshy regression runner", "Meshy provenance clerk", "Meshy QA evidence intake", "Meshy evidence writer"]),
    "TRN": ("training", [
        "Squad lead (training)", "Corpus intake", "Pack manifest checker", "Row counter", "Group-holdout builder",
        "Leakage checker (training)", "Trivial-baseline runner", "ENMD trainer", "ENCD trainer", "Almanac trainer",
        "PINO comparer", "Chaos A/B runner", "WeightNet lane keeper", "Garment-net lane keeper",
        "Map-tag lane keeper", "Checkpoint verifier", "Parameter counter", "Kaggle quota checker",
        "Kaggle eval-only runner", "GPU lane scheduler", "Run-ID ledger clerk", "Metrics verifier",
        "Promotion gate keeper", "Training provenance clerk", "Training evidence writer"]),
    "QAG": ("qa_gates", [
        "Squad lead (QA/gates)", "Khronos validator runner", "three.js loader runner", "Godot import runner",
        "Blender acceptance runner", "Full-suite runner", "Failing-first test reviewer", "Claim labeller",
        "Measure-vs-claim auditor", "Hash verifier", "Archive safety auditor", "Key-file sweeper",
        "Public-repo hygiene sweeper", "Budget certifier", "NEAREST sampler checker", "Mipmap checker",
        "Visual before/after comparer", "Phone-view grader", "Tablet run tracker", "Regression bisector",
        "Flaky-run detector", "Rollback verifier", "Gate register keeper", "Conflict resolver",
        "QA evidence writer"]),
    "REG": ("register", [
        "Squad lead (register)", "Register intake (AgentGPT)", "Gate revision tracker", "Decision log clerk",
        "Needs-from-Steven clerk", "Needs-from-Sigma clerk", "Needs-from-AgentGPT clerk", "Defect ranker",
        "Backlog groomer", "Evidence index keeper", "README section keeper", "CLAUDE.md keeper",
        "Commit ledger clerk", "Bundle ledger clerk", "Zip accounting clerk", "Licence ledger clerk",
        "Provenance ledger clerk", "Quarantine ledger clerk", "Lessons librarian", "Open-questions librarian",
        "Council relay clerk", "Status-line writer", "Report drafter", "Packet archivist",
        "Register evidence writer"]),
    "REL": ("release", [
        "Squad lead (release)", "Local commit preparer", "Commit message writer", "Attribution checker",
        "Bundle builder", "Bundle verifier", "Evidence zipper", "Zip hash recorder", "Push-approval gate keeper",
        "Branch guard", "Kit packer", "Kit self-tester", "Kit doctor", "Release notes writer", "Rollback planner",
        "Versioned-candidate keeper", "Mastered-system guard", "Device handoff preparer", "Phone transfer packer",
        "Sigma transfer packer", "Godot export checker", "Android frametime runner", "Release regression runner",
        "Release provenance clerk", "Release evidence writer"]),
    # V9.10.5: Steven's 12-20 lanes (SFX, physics, gameplay mechanics) and the Map Maker / Character Maker prototype
    "SFX": ("sound", [
        "Squad lead (sound)", "Footstep foley maker", "Surface-map reader", "Spatial audio wirer", "Ambience bed maker",
        "UI sound maker", "Vehicle sound maker", "Water sound maker", "Impact sound maker", "Voice-bark planner",
        "Music-sting maker", "Loudness normaliser", "Loop-seam checker", "Distinctness auditor", "Clipping checker",
        "Sample-rate checker", "Audio bus mixer", "Attenuation tuner", "Occlusion checker", "Sound-event tester",
        "Audio licence checker", "Audio provenance clerk", "Audio budget keeper", "Audio regression runner",
        "Sound evidence writer"]),
    "PHY": ("physics", [
        "Squad lead (physics)", "Cloth contact checker", "Collision shape fitter", "Character controller tuner",
        "Step-height checker", "Slope limiter", "Ragdoll builder", "Joint-limit setter", "Vehicle body builder",
        "Wheel collider tuner", "Buoyancy tuner", "Water-volume checker", "Trigger-volume wirer", "Tunnelling checker",
        "Physics tick timer", "Contact-pair counter", "Self-intersection checker", "Penetration measurer",
        "Rest-state checker", "Prop physics placer", "Physics profiler", "Physics regression runner",
        "Physics provenance clerk", "Physics spec writer", "Physics evidence writer"]),
    "GMP": ("gameplay", [
        "Squad lead (gameplay)", "Controls mapper (keyboard)", "Touch controls builder", "Gamepad mapper",
        "Camera rig tuner", "Parkour tier designer", "Vault builder", "Ledge-climb builder", "Errand designer",
        "Interaction prompt writer", "NPC placer", "PvE encounter designer", "Co-op session planner",
        "Mini-game builder (domino)", "HUD layout checker", "Accessibility checker", "Input latency timer",
        "Bot play-tester", "Desktop play-tester", "Phone play-tester", "Tablet run keeper", "Difficulty tuner",
        "Gameplay regression runner", "Gameplay spec writer", "Gameplay evidence writer"]),
    "EDT": ("editor tools", [
        "Squad lead (editor tools)", "Fly-camera builder", "Selection picker", "Placement tool builder", "Gizmo builder",
        "Palette builder", "Undo-stack keeper", "Layout saver", "Layout loader", "Snapping checker",
        "Character maker builder", "Body picker", "Garment picker", "Clip previewer", "Rigger front end",
        "Animator timeline builder", "Sculpt brush builder", "Editor touch controls", "Editor keyboard map",
        "Editor bot tester", "Editor shot director", "Editor profiler", "Editor regression runner",
        "Editor spec writer", "Editor evidence writer"]),
}

# Where an instance of a squad may propose changes (it writes only inside its own workspace; the orchestrator applies
# accepted proposals to these repo paths, with a failing-first test). Read access is the whole checkout.
PROPOSE_SCOPE = {
    "MAP": ["edon_studio/map_maker/"], "LID": ["edon_studio/map_maker/"], "BLD": ["edon_studio/map_maker/godot/"],
    "INT": ["edon_studio/map_maker/godot/"], "CHR": ["edon_studio/acceptance/", "edon_studio/edon_fit_rig.py"],
    "OUT": ["edon_studio/acceptance/", "edon_studio/edon_garment.py"], "ANM": ["edon_studio/acceptance/"],
    "MSY": ["edon_studio/acceptance/"], "TRN": ["neural/", "edon_studio/training_ledger.py"],
    "QAG": ["edon_studio/tests/"], "REG": ["docs/"], "REL": ["docs/"],
    "SFX": ["edon_studio/sfx/", "edon_studio/map_maker/godot/", "edon_studio/acceptance/"],
    "PHY": ["edon_studio/acceptance/", "edon_studio/map_maker/godot/"],
    "GMP": ["edon_studio/map_maker/godot/", "edon_studio/map_maker/"],
    "EDT": ["edon_studio/map_maker/", "edon_studio/acceptance/"],
}


def roster():
    """The 400 roles: [{id, squad, squad_name, title, lead, evidence_writer, propose_scope}]."""
    out = []
    for code, (sname, titles) in SQUADS.items():
        for i, t in enumerate(titles, 1):
            out.append({"id": f"{code}-{i:02d}", "squad": code, "squad_name": sname, "title": t,
                        "lead": i == 1, "evidence_writer": i == len(titles), "propose_scope": PROPOSE_SCOPE[code]})
    return out


def role(role_id: str) -> dict:
    for r in roster():
        if r["id"] == role_id:
            return r
    raise KeyError(f"no role {role_id!r}")
