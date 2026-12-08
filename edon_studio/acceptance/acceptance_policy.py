"""Fail-closed numerical playback predicate; never visual certification."""
import math

def blender_record_passed(rec, samples):
    actions=rec.get("actions", [])
    return bool(rec.get("imported") and not rec.get("error") and not rec.get("errors")
                and rec.get("armatures",0)==1 and (rec.get("joints") or 0)>0
                and (rec.get("vertices") or 0)>0 and actions
                and all(not a.get("error") and a.get("frames_sampled")==samples
                        and a.get("nan_vertices")==0
                        and isinstance(a.get("max_displacement_m"),(float,int))
                        and math.isfinite(a["max_displacement_m"]) for a in actions))
