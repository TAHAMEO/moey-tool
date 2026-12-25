#!/usr/bin/env python3
"""Turns CLIPFORGE's most valuable Python files into native programs, in a copy that is about to be packed:

    python tools/protect/compile_backend.py <packed copy>/backend

Each listed file becomes a compiled module (.pyd on Windows, .so on Linux) and its .py is deleted from the copy.
Needs Cython, setuptools and a C compiler, and has to run on the system the copy is for, with the same Python
version (3.12): a Windows copy is compiled on Windows. It refuses to work inside a Git project, where it would
delete the real source code.

This makes reading and changing the code slow specialist work. It doesn't make it impossible.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

#: The video engine, the licence check, and every place that asks it.
WHAT = ("licensing", "media", "shorts", "editorial", "visual", "api/app.py", "api/routes/licence.py", "jobs/worker.py",
        "mcp_server/stdio.py")
#: Stay as they are: Pydantic doesn't accept compiled methods in its models. Data definitions only.
NOT = ("editorial/contracts.py",)

_BUILD = """
import sys
from Cython.Build import cythonize
from Cython.Compiler import Options
from setuptools import Extension, setup

Options.docstrings = False
Options.emit_code_comments = False
name, source, out, work = sys.argv[1:5]
flags = ["/O1"] if sys.platform == "win32" else ["-O1", "-g0"]
link = [] if sys.platform == "win32" else ["-s"]
setup(name="clipforge-native", packages=[], py_modules=[], script_args=["-q", "build_ext", "--build-lib", out, "--build-temp", work],
      ext_modules=cythonize([Extension(name, [source], extra_compile_args=flags, extra_link_args=link)], quiet=True,
                            build_dir=work, compiler_directives={"language_level": 3, "binding": True,
                                                                 "annotation_typing": False}))
"""


def files(package: Path) -> list[Path]:
    found: list[Path] = []
    for item in WHAT:
        path = package / item
        if not path.exists():
            raise SystemExit(f"{path} doesn't exist: update WHAT in {Path(__file__).name}")
        found += sorted(path.rglob("*.py")) if path.is_dir() else [path]
    left_out = {package / item for item in NOT}
    return [path for path in found if path not in left_out]


def compile_one(source: Path, backend: Path, temp: Path) -> tuple[Path, str | None]:
    # Built from a bare copy of the package, by its short path: the result names no folder of the builder's PC.
    relative = source.relative_to(backend).with_suffix("")
    name = ".".join(relative.parts)
    work = temp / name
    work.mkdir()
    run = subprocess.run([sys.executable, "-c", _BUILD, name, str(relative.with_suffix(".py")), str(work / "out"), str(work / "c")],
                         cwd=temp / "source", capture_output=True, text=True, check=False)
    built = work / "out" / relative.parent / (relative.name + sysconfig.get_config_var("EXT_SUFFIX"))
    if run.returncode != 0 or not built.is_file():
        return source, (run.stderr or run.stdout or "nothing was built")[-1500:]
    shutil.move(built, source.parent / built.name)
    return source, None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("backend", type=Path)
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 2)
    parser.add_argument("--only", default="", help="only files whose path contains this (for trying it out)")
    args = parser.parse_args()
    backend = args.backend.resolve()
    if any((parent / ".git").exists() for parent in (backend, *backend.parents)):
        raise SystemExit("This is a Git project, not a packed copy: compiling here would delete the real source code.")
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Run this with Python 3.12: compiled files only work with the version that built them.")
    sources = [s for s in files(backend / "clipforge") if not args.only or args.only in s.as_posix()]
    with tempfile.TemporaryDirectory() as temp, ThreadPoolExecutor(args.jobs) as pool:
        shutil.copytree(backend / "clipforge", Path(temp) / "source" / "clipforge",
                        ignore=lambda folder, names: [n for n in names if not n.endswith(".py") and not (Path(folder) / n).is_dir()])
        results = list(pool.map(lambda s: compile_one(s, backend, Path(temp)), sources))
    failed = [(source, problem) for source, problem in results if problem]
    for source, problem in failed:
        print(f"NOT COMPILED {source.relative_to(backend)}\n{problem}\n", file=sys.stderr)
    if failed:
        return 1  # nothing is deleted: a half-protected copy must not be mistaken for a finished one
    for source in sources:
        source.unlink()
    for cache in (backend / "clipforge").rglob("__pycache__"):
        shutil.rmtree(cache)
    print(f"{len(sources)} files compiled; their source is gone from {backend}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
