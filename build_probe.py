"""Compile a test-only extension against a configured pinned CPython build."""

import argparse
import json
from pathlib import Path
import shlex
import subprocess
import sys

p = argparse.ArgumentParser(description=__doc__)
p.add_argument("source", type=Path)
p.add_argument("build", type=Path)
p.add_argument("--output", type=Path, required=True)
a = p.parse_args()
root, build, out = (path.resolve() for path in (a.source, a.build, a.output))
if sys.platform not in ("darwin", "linux"):
    p.error("Probe compiler driver currently supports macOS and Linux")
query = 'import json,sysconfig; print(json.dumps({k:sysconfig.get_config_var(k) for k in ("CC","CFLAGS","EXT_SUFFIX","Py_GIL_DISABLED")}))'
baseline = next(
    (
        build / name
        for name in ("python.baseline.exe", "python.baseline")
        if (build / name).is_file()
    ),
    None,
)
if baseline is None:
    p.error("Preserve the baseline as python.baseline.exe (macOS) or python.baseline (Linux)")
config = json.loads(subprocess.check_output([str(baseline), "-c", query]))
if not config["Py_GIL_DISABLED"]:
    p.error("Free-threaded build required")
out.mkdir(parents=True, exist_ok=True)
command = shlex.split(config["CC"]) + shlex.split(config["CFLAGS"])
command += ["-std=c11", "-fPIC", "-shared"]
if sys.platform == "darwin":
    command += ["-undefined", "dynamic_lookup"]
command += [
    f"-I{root / 'Include'}",
    f"-I{root / 'Include/internal'}",
    f"-I{build}",
    str(Path(__file__).with_name("progress_probe.c").resolve()),
    "-o",
    str(out / ("_qsbr_probe" + config["EXT_SUFFIX"])),
]
subprocess.run(command, check=True)
(out / "compile.json").write_text(json.dumps({"argv": command, "config": config}, indent=2) + "\n")
print(out)
