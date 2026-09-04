#!/usr/bin/env python3
"""Bridge for driving a running Unreal Editor from the command line.

It reuses the ``remote_execution`` module that ships with the engine's
Python Script Plugin, so no third-party dependency is needed.

Prerequisites, inside the editor:
  * Plugins  -> enable "Python Editor Script Plugin" and "Editor Scripting Utilities"
  * Project Settings -> Plugins -> Python -> check "Enable Remote Execution"
  * Restart the editor and leave it open while this script runs.

Examples:
  python Tools/ue_remote.py -c "print(unreal.SystemLibrary.get_engine_version())"
  python Tools/ue_remote.py -e "len(unreal.EditorAssetLibrary.list_assets('/Game'))"
  python Tools/ue_remote.py -f Tools/ue_snippets/list_assets.py
  python Tools/ue_remote.py --list-nodes
"""

from __future__ import annotations

import argparse
import glob
import os
import sys
import time

DEFAULT_ENGINE_GLOBS = (
    # Windows
    r"C:\Program Files\Epic Games\UE_*",
    r"D:\Program Files\Epic Games\UE_*",
    r"C:\Epic Games\UE_*",
    # macOS
    "/Users/Shared/Epic Games/UE_*",
    "/Applications/Epic Games/UE_*",
    # Linux / source builds
    os.path.expanduser("~/UnrealEngine"),
    os.path.expanduser("~/Epic Games/UE_*"),
    "/opt/UnrealEngine",
)


def find_remote_execution_module(engine_dir: str | None) -> str:
    """Return the directory holding the engine's remote_execution.py."""
    roots: list[str] = []
    if engine_dir:
        roots.append(engine_dir)
    else:
        env = os.environ.get("UE_ENGINE_DIR") or os.environ.get("UNREAL_ENGINE_DIR")
        if env:
            roots.append(env)
        for pattern in DEFAULT_ENGINE_GLOBS:
            roots.extend(sorted(glob.glob(pattern), reverse=True))

    for root in roots:
        if not os.path.isdir(root):
            continue
        # Engine root, or the directory above it (an .uproject folder won't match).
        for base in (root, os.path.join(root, "Engine")):
            hits = glob.glob(
                os.path.join(base, "Plugins", "**", "remote_execution.py"),
                recursive=True,
            )
            if hits:
                return os.path.dirname(hits[0])

    raise SystemExit(
        "Could not locate remote_execution.py.\n"
        "Set UE_ENGINE_DIR to your engine install (the folder containing 'Engine'),\n"
        "or pass --engine-dir. Searched: " + ", ".join(roots or ["<nothing>"])
    )


def connect(remote, config_kwargs, timeout: float, node_id: str | None):
    """Start discovery and open a command connection to an editor node."""
    config = remote.RemoteExecutionConfig()
    for key, value in config_kwargs.items():
        if value:
            setattr(config, key, value)

    conn = remote.RemoteExecution(config)
    conn.start()

    deadline = time.time() + timeout
    nodes = []
    while time.time() < deadline:
        nodes = conn.remote_nodes
        if nodes:
            break
        time.sleep(0.25)

    if not nodes:
        conn.stop()
        raise SystemExit(
            "No Unreal Editor answered on the multicast group.\n"
            "Check that the editor is running, that 'Enable Remote Execution' is on,\n"
            "and that --multicast-group / --bind-address match Project Settings > Python."
        )
    return conn, nodes


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Python inside a live Unreal Editor.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("-c", "--command", help="Python statement(s) to execute.")
    source.add_argument("-e", "--eval", dest="expression", help="Python expression to evaluate.")
    source.add_argument("-f", "--file", help="Local .py file to execute in the editor.")
    parser.add_argument("--list-nodes", action="store_true", help="List discovered editors and exit.")
    parser.add_argument("--engine-dir", help="Engine install root (folder containing 'Engine').")
    parser.add_argument("--node-id", help="Target a specific editor node id.")
    parser.add_argument("--multicast-group", help="host:port, must match Project Settings (default 239.0.0.1:6766).")
    parser.add_argument("--bind-address", help="Multicast bind address, e.g. 127.0.0.1 on multi-NIC machines.")
    parser.add_argument("--timeout", type=float, default=5.0, help="Seconds to wait for editor discovery.")
    args = parser.parse_args()

    if not args.list_nodes and not (args.command or args.expression or args.file):
        parser.error("one of -c/-e/-f is required (or --list-nodes)")

    sys.path.insert(0, find_remote_execution_module(args.engine_dir))
    import remote_execution as remote  # noqa: E402  (path set above)

    config_kwargs = {"multicast_bind_address": args.bind_address}
    if args.multicast_group:
        host, _, port = args.multicast_group.partition(":")
        config_kwargs["multicast_group_endpoint"] = (host, int(port or 6766))

    conn, nodes = connect(remote, config_kwargs, args.timeout, args.node_id)
    try:
        if args.list_nodes:
            for node in nodes:
                print(f"{node.node_id}  {node.data}")
            return 0

        if args.file:
            with open(args.file, "r", encoding="utf-8") as handle:
                body = handle.read()
            mode = remote.MODE_EXEC_FILE
        elif args.expression:
            body, mode = args.expression, remote.MODE_EVAL_STATEMENT
        else:
            body, mode = args.command, remote.MODE_EXEC_STATEMENT

        conn.open_command_connection(args.node_id or nodes)
        result = conn.run_command(body, exec_mode=mode)
    finally:
        conn.stop()

    for entry in result.get("output") or []:
        stream = sys.stderr if entry.get("type") in ("Error", "Warning") else sys.stdout
        print(entry.get("output", ""), file=stream)

    if result.get("result") not in (None, "None", ""):
        print(result["result"])

    if not result.get("success", False):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
