"""Capture the active editor viewport to Saved/Screenshots. Run via Tools/ue_remote.py -f."""

import unreal

unreal.AutomationLibrary.take_high_res_screenshot(1920, 1080, "claude_viewport.png")
print("screenshot queued -> Saved/Screenshots/claude_viewport.png")
