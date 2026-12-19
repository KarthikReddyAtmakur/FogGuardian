"""Scan all Git-staged content without emitting values."""

import subprocess

from scripts.package import scan


def staged():
    names = (
        subprocess.check_output(
            ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"]
        )
        .decode()
        .split(chr(0))
    )
    for filename in filter(None, names):
        scan(filename, subprocess.check_output(["git", "show", ":" + filename]))
    print("Staged files passed scan", len(names) - 1)


if __name__ == "__main__":
    staged()
