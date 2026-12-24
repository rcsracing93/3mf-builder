#!/usr/bin/env python3
"""Patch a project that an older Studio saved, with the presets of that same Studio, and slice the result in it (real Studio, CI).
The input is the real save in tests/data. The installed Studio is a data folder in a temp folder: system/ is the presets folder of the
extracted AppImage, BambuStudio.conf names its version.
Usage: python3 tests/studio_patch_older.py --studio-dir studio/squashfs-root --version 2.9.1
Exit 0 when the patch was made, Studio sliced it, and the G-code has the two changed settings."""
import json, os, subprocess, sys, tempfile
H = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, H)
import harness, studio_slice  # noqa: E402


def main(argv):
    sdir = os.path.abspath(argv[argv.index("--studio-dir") + 1])
    version = argv[argv.index("--version") + 1]
    save = os.path.join(H, "data", "four-color-autocalc-%s.3mf" % version.replace(".", ""))
    tmp = tempfile.mkdtemp(prefix="patch_older.")
    data = os.path.join(tmp, "BambuStudio")
    os.makedirs(data)
    os.symlink(os.path.join(sdir, "resources", "profiles"), os.path.join(data, "system"))
    with open(os.path.join(data, "BambuStudio.conf"), "w") as fh:
        json.dump({"app": {"version": ".".join("%02d" % int(x) for x in version.split(".")) + ".00"}}, fh)
    job, out = os.path.join(tmp, "p.toml"), os.path.join(tmp, "p.3mf")
    with open(job, "w") as fh:
        fh.write('patch = "%s"\noutput = "p.3mf"\n[settings]\nwall_loops = 4\n[[filament]]\nslot = 2\n[filament.settings]\nnozzle_temperature = 215\n' % save)
    env = {k: v for k, v in os.environ.items() if k != "BAMBU_STUDIO_PROFILES"}
    r = subprocess.run([sys.executable, "-I", os.path.join(H, "..", "scripts", "build_bambu_3mf.py"), job], env=dict(env, XDG_CONFIG_HOME=tmp))
    if r.returncode or not os.path.exists(out):
        print("FAIL the patch was not made")
        return 1
    gdir = os.path.join(tmp, "gcode")
    rc, _log, _secs, res = studio_slice.slice_once(sdir, out, gdir)
    files = studio_slice.gcode_files(gdir)
    print("Studio %s: exit %s, return_code %s, %d G-code file(s)" % (version, rc, (res or {}).get("return_code"), len(files)))
    if rc or not files:
        print("FAIL Studio did not slice the patched file")
        return 1
    blk = harness.config_block(files[0])
    got = blk.get("wall_loops"), harness.slot_value(blk.get("nozzle_temperature", ""), 1, 4)
    print("%s G-code: wall_loops and the nozzle temperature of filament 2: %s" % ("PASS" if got == ("4", "215") else "FAIL", got))
    return 0 if got == ("4", "215") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
