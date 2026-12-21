# Part of zen_quake2 by Len Mudgett (ML Productions).
# Support this work: https://www.patreon.com/mlproductions
# Source: https://github.com/ml-productions/zen_quake2

# gen_pak.py -- pack the port's NEW assets into a release pak.
#
# The repo-root baseq2/ tree is the canonical manifest of every asset this
# port adds on top of retail (generated models, decal/sprite textures, HUD
# icons, ...). This packs that whole tree into build/baseq2/pak9.pak (the
# engine auto-loads pak0..pak9) and writes a manifest listing beside it.
#
# CAUTION for development: the engine searches paks BEFORE loose files, so
# a stale pak9.pak SHADOWS freshly copied loose assets. Only generate this
# for a release; delete build/baseq2/pak9.pak to go back to loose-file dev.
#
# Author: Len Mudgett

import sys

from q2gen import ROOT, write_pak

SRC = ROOT / "baseq2"
OUT = ROOT / "build" / "baseq2" / "pak9.pak"
MANIFEST = ROOT / "build" / "baseq2" / "pak9_manifest.txt"


def main():
    # head.md2 files are carved from the retail models (tools/gen_heads.py):
    # players generate their own, so they never go into a release pak
    files = sorted(p for p in SRC.rglob("*")
                   if p.is_file() and p.name.lower() != "head.md2")
    if not files:
        sys.exit(f"no assets under {SRC}")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    try:
        entries = write_pak(OUT, ((p.relative_to(SRC).as_posix().lower(),
                                   p.read_bytes()) for p in files))
    except ValueError as e:
        sys.exit(str(e))
    MANIFEST.write_text(
        "# assets added by this port, packed into pak9.pak\n"
        + "\n".join(f"{flen:>9}  {name}" for name, _f, flen in entries) + "\n")

    total = sum(flen for _n, _f, flen in entries)
    print(f"wrote {OUT}  ({len(entries)} files, {total/1024:.0f} KB)")
    print(f"wrote {MANIFEST}")
    print("NOTE: paks shadow loose files -- delete pak9.pak for loose-file dev.")


if __name__ == "__main__":
    main()
