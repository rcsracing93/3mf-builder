#!/usr/bin/env python3
"""Pack the Bambu vendor profiles of one Studio tag into studio/<version>/profiles.zip.

Usage: vendor_profiles.py <studio-checkout> <tag> <out.zip>
Packs resources/profiles/BBL.json, the model files (BBL/*.json) and BBL/{machine,process,filament}/**/*.json
unchanged. Images are skipped. Fixed dates and sorted names: the same source gives the same zip.
Writes SOURCE with the tag and commit next to the zip.
"""
import os, subprocess, sys, zipfile

STAMP = (2000, 1, 1, 0, 0, 0)


def profile_files(prof):
    """The files to pack, as paths relative to the profiles folder, sorted, with / separators."""
    out = ["BBL.json"] + ["BBL/" + n for n in os.listdir(os.path.join(prof, "BBL")) if n.endswith(".json")]
    for sub in ("machine", "process", "filament"):
        for d, _dirs, names in os.walk(os.path.join(prof, "BBL", sub)):
            out += [os.path.relpath(os.path.join(d, n), prof).replace(os.sep, "/") for n in names if n.endswith(".json")]
    return sorted(out)


def pack(prof, out):
    """Write the zip. Returns the number of files."""
    names = profile_files(prof)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for n in names:
            i = zipfile.ZipInfo(n, STAMP)
            i.compress_type = zipfile.ZIP_DEFLATED
            i.external_attr = 0o644 << 16
            with open(os.path.join(prof, n), "rb") as f:
                z.writestr(i, f.read())
    return len(names)


def main(argv):
    if len(argv) != 4:
        print(__doc__); return 2
    src, tag, out = argv[1], argv[2], argv[3]
    n = pack(os.path.join(src, "resources", "profiles"), out)
    try:
        commit = subprocess.run(["git", "-C", src, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    except OSError:
        commit = "unknown"
    with open(os.path.join(os.path.dirname(os.path.abspath(out)), "SOURCE"), "w") as f:
        f.write("repository: https://github.com/bambulab/BambuStudio\ntag: %s\ncommit: %s\nfiles: resources/profiles/BBL.json, BBL/*.json, BBL/{machine,process,filament}/*.json (packed unchanged in profiles.zip, %d files)\nlicense: AGPL-3.0 (BambuStudio)\n" % (tag, commit, n))
    print("packed", n, "files into", out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
