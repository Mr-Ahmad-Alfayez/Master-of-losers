"""Report the open level and the actors it contains. Run via Tools/ue_remote.py -f."""

import unreal

subsystem = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
world = subsystem.get_editor_world()
print(f"level: {world.get_name()}")

actor_subsystem = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
actors = actor_subsystem.get_all_level_actors()

by_class = {}
for actor in actors:
    name = actor.get_class().get_name()
    by_class[name] = by_class.get(name, 0) + 1

print(f"{len(actors)} actors")
for name, count in sorted(by_class.items(), key=lambda item: -item[1]):
    print(f"  {count:5d}  {name}")
