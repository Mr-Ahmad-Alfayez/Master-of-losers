# Master of Losers

Unreal Engine game project.

## Driving the editor

A running editor is controlled through `Tools/ue_remote.py`, which speaks the
engine's Python remote-execution protocol. Prefer it over asking the user to
click through the UI.

```bash
python Tools/ue_remote.py --list-nodes                      # is an editor listening?
python Tools/ue_remote.py -c "<python statements>"          # execute
python Tools/ue_remote.py -e "<python expression>"          # evaluate and print
python Tools/ue_remote.py -f Tools/ue_snippets/foo.py       # run a file in-editor
```

Set `UE_ENGINE_DIR` to the engine install root if auto-detection fails.
Reusable in-editor scripts live in `Tools/ue_snippets/`.

Setup steps for remote execution are in `docs/UNREAL_CONTROL_AR.md`, along with
the Build / BuildCookRun / automation-test command lines.

## Conventions

- Gameplay logic goes in C++ under `Source/`; expose it to designers with
  `UFUNCTION(BlueprintCallable)` rather than authoring complex Blueprint graphs.
- `.uasset` and `.umap` are Git LFS objects and are `lockable`. Lock before
  editing a shared asset: `git lfs lock <path>`.
- Never commit `Binaries/`, `Intermediate/`, `Saved/`, or `DerivedDataCache/`.
- After changing C++ headers, regenerate project files and build the Editor
  target before asking the user to reopen the editor.
