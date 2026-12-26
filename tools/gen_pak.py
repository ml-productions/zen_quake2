# Part of zen_quake2 by Len Mudgett (ML Productions).
# Support this work: https://www.patreon.com/cw/mlprod
# Source: https://github.com/ml-productions/zen_quake2

# gen_pak.py -- pack the port's NEW assets into release paks.
#
# The repo-root baseq2/ tree is the canonical manifest of every asset this
# port adds on top of retail. It is split in two (the engine auto-loads
# only pak0..pak9):
#
#   pak8.pak  content for new weapons and enemies: everything under
#             models/, sound/ and pics/ (models, skins, sounds, HUD icons)
#   pak9.pak  everything else: effect textures (decals) and sprites
#
# Each gets a manifest listing beside it.
#
# CAUTION for development: the engine searches paks BEFORE loose files, so
# stale paks SHADOW freshly copied loose assets. Only generate these for a
# release; delete build/baseq2/pak8.pak and pak9.pak to go back to
# loose-file dev.
#
# Author: Len Mudgett

import sys

from q2gen import ROOT, write_pak

SRC = ROOT / "baseq2"
OUT_DIR = ROOT / "build" / "baseq2"

CONTENT_DIRS = ("models", "sound", "pics")
PAKS = (
    ("pak8", "new weapon and enemy content (models, skins, sounds, icons)",
     lambda rel: rel.split("/", 1)[0] in CONTENT_DIRS),
    ("pak9", "effect textures and sprites",
     lambda rel: rel.split("/", 1)[0] not in CONTENT_DIRS),
)


def main():
    # head.md2 files are carved from the retail models (tools/gen_heads.py):
    # players generate their own, so they never go into a release pak
    files = sorted(p for p in SRC.rglob("*")
                   if p.is_file() and p.name.lower() != "head.md2")
    if not files:
        sys.exit(f"no assets under {SRC}")

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for name, what, wanted in PAKS:
        picked = [(p.relative_to(SRC).as_posix().lower(), p) for p in files]
        picked = [(rel, p) for rel, p in picked if wanted(rel)]
        out = OUT_DIR / f"{name}.pak"
        manifest = OUT_DIR / f"{name}_manifest.txt"
        if not picked:
            print(f"skipped {out} (nothing to pack)")
            continue
        try:
            entries = write_pak(out, ((rel, p.read_bytes()) for rel, p in picked))
        except ValueError as e:
            sys.exit(str(e))
        manifest.write_text(
            f"# {what}, packed into {name}.pak\n"
            + "\n".join(f"{flen:>9}  {n}" for n, _f, flen in entries)
            + "\n")
        total = sum(flen for _n, _f, flen in entries)
        print(f"wrote {out}  ({len(entries)} files, {total/1024:.0f} KB)")
        print(f"wrote {manifest}")
    print("NOTE: paks shadow loose files -- delete pak8.pak and pak9.pak "
          "for loose-file dev.")


if __name__ == "__main__":
    main()
