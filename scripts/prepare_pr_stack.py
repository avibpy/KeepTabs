#!/usr/bin/env python3
"""Prepare four local review artifacts. This command never pushes or opens PRs."""

import hashlib
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SLICES = (
    ("keeptabs/slice-1", "origin/main", "main", "115feae"),
    ("keeptabs/slice-2", "keeptabs/slice-1", "keeptabs/slice-1", "4cf21a7"),
    ("keeptabs/slice-3", "keeptabs/slice-2", "keeptabs/slice-2", "5cfb16b"),
    ("keeptabs/slice-4", "keeptabs/slice-3", "keeptabs/slice-3", None),
)


def git(*args: str) -> bytes:
    executable = shutil.which("git")
    if executable is None:
        raise RuntimeError("Git is required")
    # Static verbs/refs and local output paths only; no shell, CLI-supplied verbs,
    # hooks/fsmonitor, external diff/textconv, push or PR operations are executed.
    return subprocess.check_output(  # noqa: S603 -- fixed local Git calls below
        [executable, "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", *args],
        cwd=ROOT,
    )


def main() -> None:
    if git("status", "--porcelain").strip():
        raise RuntimeError("Commit the reviewed source before preparing the publication bundle")
    out = ROOT / ".context" / "publication"
    out.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, object]] = []
    for number, (head, comparison, base, expected) in enumerate(SLICES, 1):
        commit = git("rev-parse", head).decode().strip()
        if expected and commit != git("rev-parse", expected).decode().strip():
            raise RuntimeError("A lower review boundary changed")
        git("merge-base", "--is-ancestor", comparison, head)
        if number == 4:
            git("merge-base", "--is-ancestor", "5cb0407", head)
        patch = git("diff", "--no-ext-diff", "--no-textconv", "--binary", f"{comparison}...{head}")
        (out / f"slice{number}.patch").write_bytes(patch)
        body = (ROOT / f"docs/pull-requests/slice{number}.md").read_bytes()
        (out / f"slice{number}.md").write_bytes(body)
        rows.append(
            {
                "slice": number,
                "head": head,
                "base": base,
                "commit": commit,
                "patch_sha256": hashlib.sha256(patch).hexdigest(),
                "body_sha256": hashlib.sha256(body).hexdigest(),
            }
        )
    bundle = out / "keeptabs-pr-stack.bundle"
    git("bundle", "create", str(bundle), *(row[0] for row in SLICES))
    git("bundle", "verify", str(bundle))
    manifest = {
        "publication_authorized": False,
        "pushed": False,
        "remote_prs_created": False,
        "review_base": git("rev-parse", "origin/main").decode().strip(),
        "order": rows,
        "bundle_sha256": hashlib.sha256(bundle.read_bytes()).hexdigest(),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    commands = [
        "# OWNER ACTIONS ONLY AFTER EXPLICIT PUBLICATION AUTHORIZATION",
        "git push origin " + " ".join(row[0] for row in SLICES),
    ]
    for number, (head, _, base, _) in enumerate(SLICES, 1):
        commands.append(
            f"gh pr create --head {head} --base {base} --title 'KeepTabs Slice {number}' "
            f"--body-file .context/publication/slice{number}.md"
        )
    (out / "owner-publication-commands.txt").write_text("\n".join(commands) + "\n")


if __name__ == "__main__":
    main()
