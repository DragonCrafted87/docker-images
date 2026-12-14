# pylint: disable=c-extension-no-member
"""VRM 1.0 export through the add-on. Not covered by prove.sh."""

import os
import sys

import bpy


def main() -> None:
    destination = os.environ["MODEL_VRM_OUT"]
    armature = ""
    for obj in bpy.data.objects:
        if obj.type == "ARMATURE":
            armature = obj.name
            break
    result = bpy.ops.export_scene.vrm(
        filepath=destination, armature_object_name=armature
    )
    if set(result) != {"FINISHED"}:
        print(f"vrm export returned {result}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
