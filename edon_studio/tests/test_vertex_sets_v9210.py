"""V9.2.10: limb vertex membership for the fight and sport labs' overlap exclusions.

A single-bone rule (some bone of the limb carries > 0.3) misses smoothly skinned fingertips whose weight
is spread over several finger bones; those vertices were then counted as body overlap inside strike and
block windows (fight lab boxing, frame 124: 5.5 cm on Leo's ring fingertip)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "fight_lab"))
from fight_export import in_bone_set  # noqa: E402

ARM_L = {"hand_l", "lowerarm_l", "ring_02_l", "ring_03_l", "middle_03_l", "pinky_03_l"}


def test_spread_fingertip_weights_count_as_the_limb():
    tip = [("ring_03_l", 0.28), ("middle_03_l", 0.27), ("ring_02_l", 0.25), ("pinky_03_l", 0.20)]
    assert in_bone_set(tip, ARM_L)


def test_dominant_bone_and_outsiders():
    assert in_bone_set([("hand_l", 0.9), ("spine_03", 0.1)], ARM_L)
    assert not in_bone_set([("spine_03", 0.6), ("hand_l", 0.25), ("ring_03_l", 0.15)], ARM_L)   # 0.40 of limb
    assert not in_bone_set([("spine_03", 1.0)], ARM_L)
