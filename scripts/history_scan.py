"""Read local Git objects. Report counts only and never disclose a match."""

import subprocess

from scripts.package import scan


def git(*args):
    return subprocess.check_output(["git", *args])


if __name__ == "__main__":
    blobs = set()
    revisions = git("rev-list", "--all").splitlines()
    for rev in revisions:
        scan("commit.txt", git("show", "-s", "--format=%B", rev))
        for entry in git("ls-tree", "-rz", rev).split(b"\0"):
            if not entry:
                continue
            spec, name = entry.split(b"\t", 1)
            sha = spec.split()[2]
            scan(
                name.decode(), git("cat-file", "blob", sha) if sha not in blobs else b""
            )
            blobs.add(sha)
    print(
        "Local history scan passed",
        len(revisions),
        "commits",
        len(blobs),
        "unique blobs",
    )
