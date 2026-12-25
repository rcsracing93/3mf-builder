#!/usr/bin/env python3
"""Build a Bambu Studio project 3MF from a job file.
Usage: build_bambu_3mf.py job.toml [--out file.3mf] [--slice-check [--studio-path PATH]] [--no-summary] [--user-presets DIR] [--strict-version]
       build_bambu_3mf.py --list printer|process|filament [--printer "Bambu Lab P1S 0.4 nozzle"] [--match text]
       build_bambu_3mf.py --calib-status "My PLA" [--printer "Bambu Lab P1S 0.4 nozzle"] [--high-flow] [--user-presets DIR]
--slice-check slices the built file in your installed Bambu Studio and says whether it worked. The program is found in the usual
install places; --studio-path (a program, an app or an install folder) or the BAMBU_STUDIO_PATH variable override that.
A summary file <name>.summary.md is written next to the 3MF (settings, overrides, warnings; with --slice-check also Studio's time and
grams). --no-summary turns it off.
A job may name one of your own Studio presets (process or filament) in place of a system preset. It is read at run time from
your Studio data folder, or from --user-presets DIR (or the BAMBU_STUDIO_USER_DIR variable): the data folder, its user folder
or one id folder. Only the file of the preset the job names is read. The preset needs a parent (made from a system preset).
The system presets come from your installed Studio (its data folder, then the app), else from the bundled copy. --profiles DIR (or
the BAMBU_STUDIO_PROFILES variable) names another folder; it works with every command here.
With studio = "auto" and an installed Studio newer than the newest supported version, the file is built for the newest supported
version with a warning (a newer major version also runs the slice check by itself). --strict-version (or strict_version = true in the
job) stops instead.
A job with patch = "file.3mf" changes an existing Studio project and writes a new file (see references/job-format.md, Patch mode).
--list prints selectable Studio preset names, one per line. process and filament need --printer to show only the ones made for it.
--calib-status shows which calibration values (temperature, flow ratio, max volumetric speed, retraction) one of your own filament
presets changed against its system parent, and the next calibration step. --high-flow reads the values for the high-flow nozzle."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bambu3mf.job import load_job, JobError          # noqa: E402
from bambu3mf import package, safe_console, summary  # noqa: E402
from bambu3mf import patch, patch_job                # noqa: E402
from bambu3mf import profiles, tray                  # noqa: E402


def _opt(argv, name, default=None):
    if name in argv:
        i = argv.index(name)
        if i + 1 >= len(argv):
            raise SystemExit("%s needs a value" % name)
        return argv[i + 1]
    return default


def list_presets(argv):
    from bambu3mf.profiles import ProfileSet, ProfileError, STUDIO_VERSIONS
    kinds = {"printer": "machine", "process": "process", "filament": "filament"}
    if not argv or argv[0] not in kinds:
        print("Usage: --list printer|process|filament [--printer NAME] [--match text]", file=sys.stderr)
        return 2
    printer, match = _opt(argv, "--printer"), _opt(argv, "--match")
    rest = argv[1:]
    for k in ("--printer", "--match"):
        if k in rest:
            i = rest.index(k)
            rest = rest[:i] + rest[i + 2:]
    if rest:
        print("--list does not take %s (--help lists the options)" % rest[0], file=sys.stderr)
        return 2
    try:
        ps = ProfileSet(STUDIO_VERSIONS[-1])
        if printer:
            ps.resolve("machine", printer)                 # a wrong name is an error with the closest names, not an empty list
        kind = kinds[argv[0]]
        if kind != "machine" and printer:
            names = ps.compatible(kind, printer)
        else:
            names = ps.names(kind)
    except ProfileError as e:
        print("cannot list: %s" % e, file=sys.stderr)
        return 1
    for n in names:
        if not match or match.lower() in n.lower():
            print(n)
    return 0


def calib_status(argv):
    high_flow = "--high-flow" in argv
    argv = [a for a in argv if a != "--high-flow"]
    val = {}
    for k in ("--calib-status", "--printer", "--user-presets"):
        val[k] = _opt(argv, k)
        if k in argv:
            i = argv.index(k)
            argv = argv[:i] + argv[i + 2:]
    if argv:
        print("--calib-status does not take %s (--help lists the options)" % argv[0], file=sys.stderr)
        return 2
    from bambu3mf import calibstatus
    return calibstatus.run(val["--calib-status"], val["--printer"], val["--user-presets"], high_flow)


def main_patch(job_path, out, do_check, studio_path, write_md):
    """A job with patch = "file.3mf": change an existing Bambu Studio project (patch mode)."""
    try:
        job = patch_job.load_patch_job(job_path)
        r = patch.run(job, out, log=lambda m: print(m, file=sys.stderr))
    except patch_job.JobError as e:
        print("The patch cannot be made:", file=sys.stderr)
        for p in e.problems:
            print("  - " + p, file=sys.stderr)
        return 1
    except Exception as e:                           # noqa: BLE001
        print("The patch cannot be made: %s" % e, file=sys.stderr)
        return 1
    print(patch.format_summary(r), end="")
    info = None
    rc = 0
    if do_check or studio_path:
        from bambu3mf import studio_detect
        exe, how = studio_detect.find_cli(studio_path)
        if not exe:
            print("slice check: %s" % how, file=sys.stderr)
            rc = 1
        else:
            ok, msg, plates = studio_detect.slice_details(exe, r.path)
            print("slice check (%s): %s" % (how, msg))
            for ln in studio_detect.usage_lines(plates):
                print(ln)
            info = (ok, msg, plates)
            rc = 0 if ok else 1
    if write_md:
        _write_md(patch.write_summary_file, r, info)
    return rc


def _write_md(write, *args):
    """The summary file is an extra: when it cannot be written, the 3MF is still good."""
    try:
        write(*args)
    except OSError as e:
        print("warning: the summary file was not written: %s" % e, file=sys.stderr)


def main(argv):
    safe_console()
    if not argv or "-h" in argv or "--help" in argv:
        print(__doc__.strip())
        return 0 if argv else 2
    try:
        argv = profiles.use_argv(argv)
    except profiles.ProfileError as e:
        print(e, file=sys.stderr)
        return 2
    if "--list" in argv:
        i = argv.index("--list")
        return list_presets(argv[i + 1:i + 2] + argv[:i] + argv[i + 2:])
    if "--calib-status" in argv:
        return calib_status(argv)
    do_check = "--slice-check" in argv
    argv = [a for a in argv if a != "--slice-check"]
    write_md = "--no-summary" not in argv
    argv = [a for a in argv if a != "--no-summary"]
    strict_version = "--strict-version" in argv
    argv = [a for a in argv if a != "--strict-version"]
    studio_path = None
    if "--studio-path" in argv:
        i = argv.index("--studio-path")
        if i + 1 >= len(argv):
            print("--studio-path needs the Bambu Studio program, app or folder", file=sys.stderr)
            return 2
        studio_path = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    user_presets = None
    if "--user-presets" in argv:
        i = argv.index("--user-presets")
        if i + 1 >= len(argv):
            print("--user-presets needs the Bambu Studio data folder (or its user folder)", file=sys.stderr)
            return 2
        user_presets = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    out = None
    if "--out" in argv:
        i = argv.index("--out")
        if i + 1 >= len(argv):
            print("--out needs a file name, for example --out cube.3mf", file=sys.stderr)
            return 2
        out = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    if not argv:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    unknown = [a for a in argv if a.startswith("-")]
    if unknown:
        print("unknown option %s (--help lists the options)" % unknown[0], file=sys.stderr)
        return 2
    if len(argv) > 1:
        print("one job file at a time; %s is left over. The name of the 3MF goes after --out" % argv[1], file=sys.stderr)
        return 2
    if patch_job.is_patch_job(argv[0]):
        for name, given in (("--strict-version", strict_version), ("--user-presets", user_presets)):
            if given:
                print("warning: %s has no effect on a job with patch = \"...\"" % name, file=sys.stderr)
        return main_patch(argv[0], out, do_check, studio_path, write_md)
    try:
        job = load_job(argv[0], user_presets=user_presets, strict_version=strict_version)
        s = package.build(job, out)
    except JobError as e:
        print("The job cannot be built:", file=sys.stderr)
        for p in e.problems:
            print("  - " + p, file=sys.stderr)
        return 1
    except Exception as e:                           # config errors etc.
        print("The job cannot be built: %s" % e, file=sys.stderr)
        return 1
    if getattr(job, "studio_note", None):
        print("note: " + job.studio_note)
    auto_check = getattr(job, "auto_slice_check", False) and not (do_check or studio_path)
    job.slice_runs = bool(do_check or studio_path or auto_check)
    print(summary.format_summary(job, s), end="")
    if do_check or studio_path or auto_check:
        from bambu3mf import studio_detect
        exe, how = studio_detect.find_cli(studio_path)
        if not exe and job.swap_lines:
            print(tray.NOT_CHECKED)
        if not exe and auto_check:
            # newer major Studio: the slice check runs only when the program is found; a missing program is not an error
            print("slice check: not run (%s)" % how)
            if write_md:
                _write_md(summary.write_summary_file, job, s)
            return 0
        if auto_check:
            print("slice check: run automatically, because the installed Studio is a newer major version")
        if not exe:
            if write_md:
                _write_md(summary.write_summary_file, job, s)
            print("slice check: %s" % how, file=sys.stderr)
            return 1
        read = tray.reader(job, s.config.get("machine_pause_gcode", "")) if job.swap_lines else None
        ok, msg, plates = studio_detect.slice_details(exe, s.path, **({"read": read} if read else {}))
        print("slice check (%s): %s" % (how, msg))
        for ln in studio_detect.usage_lines(plates) + (tray.slice_lines(job, plates) if job.swap_lines else []):
            print(ln)
        if write_md:
            _write_md(summary.write_summary_file, job, s, (ok, msg, plates))
        return 0 if ok else 1
    if write_md:
        _write_md(summary.write_summary_file, job, s)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
