"""V9.2.6: the round-trip check must play the clip it was asked for.

Blender's glTF importer names each action '<clip>_<armature>'. With clips 'Mixamo_Goalkeeper_Catch'
and 'Mixamo_Goalkeeper_Catch_1' in one file, a prefix match picked the wrong one (0.767 m error)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fight_lab"))
from fight_export import pick_action  # noqa: E402

NAMES = ["Mixamo_Goalkeeper_Catch_1_SmartRigArmature", "Mixamo_Goalkeeper_Catch_SmartRigArmature",
         "Fight_Boxing_SmartRigArmature"]


def test_clip_whose_name_prefixes_another():
    assert pick_action(NAMES, "Mixamo_Goalkeeper_Catch", "SmartRigArmature") == "Mixamo_Goalkeeper_Catch_SmartRigArmature"
    assert pick_action(NAMES, "Mixamo_Goalkeeper_Catch_1", "SmartRigArmature") == "Mixamo_Goalkeeper_Catch_1_SmartRigArmature"


def test_exact_action_name_and_missing_clip():
    assert pick_action(["Walk"], "Walk", "Armature") == "Walk"
    with pytest.raises(KeyError):
        pick_action(NAMES, "Fight_Karate", "SmartRigArmature")
