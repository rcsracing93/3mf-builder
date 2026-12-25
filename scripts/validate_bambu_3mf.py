#!/usr/bin/env python3
"""Validate a Bambu Studio project 3MF.
Usage: validate_bambu_3mf.py FILE.3mf [--json] [--privacy] [--profiles DIR]      (flags may come before or after the file)
  error     Studio rejects the file or misreads it
  warning   Studio changes the value when it loads the file, the print may differ, or a check did not run
  note      a limit of this tool
  --privacy also scan for personal data (reported as warnings; never changes the exit code)
  --profiles DIR  the system presets to compare with (default: your installed Studio's, else the bundled copy)
  --json    print one JSON object: {"studio_version", "tables_applied", "findings": [...]}
Exit 0 = no errors, 1 = errors found, 2 = usage. Every finding names its rule (R1-R43, S1) or guard (G1-G6)."""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bambu3mf import profiles, safe_console, validate    # noqa: E402

FLAGS = ("--json", "--privacy")


def main(argv):
    safe_console()
    if not argv or "-h" in argv or "--help" in argv:
        print(__doc__.strip()); return 0 if argv else 2
    try:
        argv = profiles.use_argv(argv)
    except profiles.ProfileError as e:
        print(e, file=sys.stderr); return 2
    flags = [a for a in argv if a.startswith("--")]
    files = [a for a in argv if not a.startswith("--")]
    bad = [a for a in flags if a not in FLAGS]
    if bad or len(files) != 1:
        print(("unknown flag %s\n" % bad[0] if bad else "need exactly one file\n") + __doc__.strip(), file=sys.stderr); return 2
    rep = validate.validate(files[0], privacy="--privacy" in flags)
    if "--json" in flags:
        print(json.dumps(rep.as_dict(), indent=2))
    else:
        for f in rep.findings:
            print(f)
        print("%s: %d error(s), %d warning(s), %d note(s)" % ("FAIL" if rep.errors else "ok", len(rep.errors), len(rep.warnings), len(rep.notes)))
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
