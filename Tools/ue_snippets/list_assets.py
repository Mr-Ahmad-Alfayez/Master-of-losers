"""Print a summary of the assets under /Game. Run via Tools/ue_remote.py -f."""

import unreal

registry = unreal.AssetRegistryHelpers.get_asset_registry()
assets = registry.get_assets_by_path("/Game", recursive=True)

by_class = {}
for asset in assets:
    name = str(asset.asset_class_path.asset_name)
    by_class[name] = by_class.get(name, 0) + 1

print(f"{len(assets)} assets under /Game")
for name, count in sorted(by_class.items(), key=lambda item: -item[1]):
    print(f"  {count:5d}  {name}")
