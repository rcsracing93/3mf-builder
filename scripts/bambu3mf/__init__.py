"""bambu3mf - build Bambu Studio project 3MF files from the published Studio source tables."""
__version__ = "2.2.0"


def safe_console():
    """A name that the console's code page does not have (Windows, output into a pipe) prints as \\uXXXX instead of stopping the program."""
    import sys
    for s in (sys.stdout, sys.stderr):
        if hasattr(s, "reconfigure"):
            s.reconfigure(errors="backslashreplace")
