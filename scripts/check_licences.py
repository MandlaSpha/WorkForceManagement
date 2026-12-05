"""Fail when a dependency's licence is outside the allow-list (standards 7.2, gap G12).

Standard library only, so the check adds no dependency of its own. Two sources:

    uv run python ../scripts/check_licences.py python     # every package in this environment
    python ../scripts/check_licences.py pnpm               # in web/: what ships to the browser

A package passes when its licence expression is allowed: every part of an AND, at least one side
of an OR. Anything else needs an ADR and a line in EXCEPTIONS naming it.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

# The allow-list of the coding standards (MIT, BSD, Apache-2.0, ISC, PSF, MPL-2.0, PostgreSQL,
# LGPL for runtime-linked libraries), plus the public-domain-like and MIT-family variants that
# grant at least as much (0BSD, MIT-0, MIT-CMU, Zlib, CC0-1.0).
ALLOWED = {
    "MIT",
    "MIT-0",
    "MIT-CMU",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "0BSD",
    "ISC",
    "Apache-2.0",
    "PSF-2.0",
    "Python-2.0",
    "MPL-2.0",
    "PostgreSQL",
    "LGPL-2.1",
    "LGPL-3.0",
    "Zlib",
    "CC0-1.0",
}

# Allowed by a decision record only. Name -> (licence, why).
EXCEPTIONS = {
    "@fontsource-variable/urbanist": ("OFL-1.1", "ADR 0003: a font, OFL for fonts only"),
}

# Our own packages carry no licence field.
OWN = re.compile(r"^wfm(-|_|$)")

# Trove classifiers and free-text names, as old packages write them, to SPDX ids.
NAMES = {
    "mit license": "MIT",
    "mit": "MIT",
    "bsd license": "BSD-3-Clause",
    "bsd": "BSD-3-Clause",
    "3-clause bsd license": "BSD-3-Clause",
    "new bsd license": "BSD-3-Clause",
    "apache software license": "Apache-2.0",
    "apache license 2.0": "Apache-2.0",
    "apache 2.0": "Apache-2.0",
    "python software foundation license": "PSF-2.0",
    "mozilla public license 2.0 (mpl 2.0)": "MPL-2.0",
    "gnu lesser general public license v3 (lgplv3)": "LGPL-3.0",
    "gnu lesser general public license v2 or later (lgplv2+)": "LGPL-2.1",
    "isc license (iscl)": "ISC",
    "the unlicense (unlicense)": "Unlicense",
}


def spdx(term: str) -> str:
    """One licence id, with `-only`/`-or-later` and `+` folded away."""
    term = term.strip()
    term = NAMES.get(term.lower()) or term.strip("()").strip()
    term = NAMES.get(term.lower(), term)
    return re.sub(r"(-only|-or-later|\+)$", "", term)


def allowed(expression: str) -> bool:
    """True when the expression is allowed: any OR alternative whose AND parts are all allowed."""
    if not expression.strip():
        return False
    for alternative in re.split(r"\s+OR\s+|;\s*", expression):
        alternative = alternative.strip()
        if alternative.startswith("(") and alternative.endswith(")"):
            alternative = alternative[1:-1]
        parts = re.split(r"\s+AND\s+", alternative)
        if parts and all(spdx(p) in ALLOWED for p in parts):
            return True
    return False


def python_packages() -> list[tuple[str, str]]:
    import importlib.metadata as metadata

    found = []
    for dist in metadata.distributions():
        meta = dist.metadata
        name = meta["Name"] or "?"
        expression = meta.get("License-Expression") or ""
        if not expression:
            classifiers = [
                c.split(" :: ")[-1]
                for c in meta.get_all("Classifier") or []
                if c.startswith("License ::")
            ]
            # Several classifiers mean the author offers each: any one may be chosen.
            expression = " OR ".join(classifiers) or (meta.get("License") or "").strip()
            if "\n" in expression:  # a whole licence text pasted in: read its first line
                expression = expression.splitlines()[0]
        found.append((name, expression))
    return found


def pnpm_packages(path: Path | None) -> list[tuple[str, str]]:
    if path is None:  # ask pnpm, in the current folder, for the production dependencies
        pnpm = shutil.which("pnpm.cmd") or shutil.which("pnpm") or "pnpm"
        listing = subprocess.run(  # noqa: S603 - fixed arguments, no user input
            [pnpm, "licenses", "list", "--json", "--prod"],
            capture_output=True,
            check=True,
            encoding="utf-8",
        ).stdout
    else:
        listing = path.read_text(encoding="utf-8")
    data = json.loads(listing)
    return [(p["name"], licence) for licence, packages in data.items() for p in packages]


def check(packages: list[tuple[str, str]]) -> list[str]:
    problems = []
    for name, expression in sorted(packages):
        if OWN.match(name):
            continue
        if name in EXCEPTIONS:
            licence, _why = EXCEPTIONS[name]
            if spdx(expression) != licence:
                problems.append(f"{name}: now {expression!r}, its exception covers {licence}")
            continue
        if not allowed(expression):
            problems.append(f"{name}: {expression or 'no licence given'}")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) >= 2 and argv[1] == "python":
        packages = python_packages()
    elif len(argv) >= 2 and argv[1] == "pnpm":
        packages = pnpm_packages(Path(argv[2]) if len(argv) >= 3 else None)
    else:
        print(__doc__)
        return 2
    problems = check(packages)
    if problems:
        print("Licences outside the allow-list (add an ADR and an exception, or drop the package):")
        for line in problems:
            print(f"  {line}")
        return 1
    print(f"Licences: {len(packages)} packages checked, all allowed.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
