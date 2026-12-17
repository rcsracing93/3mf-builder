"""Run one test file with studio_detect.detect stubbed to return None, so no test reads the real Studio (DECISIONS 140).
A test that needs a version sets its own value after this. tests/run_all.py starts every test this way.
Usage: python3 -I tests/stub_run.py tests/test_x.py [args]"""
# shortcut: a test that starts the builder in a new process (subprocess) gets the real detect() there; upgrade with an environment
#   switch read by studio_detect when such a test needs a fixed version
import os, runpy, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
from bambu3mf import studio_detect  # noqa: E402
studio_detect.detect = lambda: None
target = os.path.abspath(sys.argv[1])
sys.argv = [target] + sys.argv[2:]
runpy.run_path(target, run_name="__main__")
