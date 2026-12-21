"""Summarize embedded image provenance for GitHub Actions."""

import html
import json
import os
import subprocess
import sys
from pathlib import Path

EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}


def images(root, raw):
    path = Path(raw)
    if (
        not raw.strip()
        or path.is_absolute()
        or ".." in path.parts
        or ".git" in path.parts
    ):
        raise ValueError
    target = root
    for part in path.parts:
        target /= part
        if target.is_symlink():
            raise ValueError
    if target.is_dir():
        for child in sorted(target.iterdir()):
            if child.name != ".git" and not child.is_symlink():
                yield from images(root, str(child.relative_to(root)))
    elif target.suffix.lower() in EXTENSIONS and target.is_file():
        yield target


def inspect(path):
    result = subprocess.run(
        ["remove-ai-watermarks", "identify", "--no-visible", "--json", str(path)],
        capture_output=True,
        check=True,
        timeout=60,
    )
    report = json.loads(result.stdout)
    signals = report["signals"]
    if not isinstance(signals, list):
        raise TypeError
    names = sorted({item["name"] for item in signals})
    if report["integrity_clashes"]:
        names.append("integrity clash")
    return ", ".join(names) or "unknown"


def cell(value):
    # Keep filenames and signal names inside one Markdown table cell.
    label = ascii(str(value))[1:-1][:240]
    return (
        "<code>"
        + html.escape(label).replace("|", "&#124;").replace("`", "&#96;")
        + "</code>"
    )


def main():
    root = Path(os.environ["GITHUB_WORKSPACE"]).resolve(strict=True)
    policy = os.environ["FAIL_ON_SIGNAL"].lower()
    try:
        if policy not in {"true", "false"}:
            raise ValueError
        paths = list(images(root, os.environ["IMAGE_PATH"]))
        if not paths:
            raise ValueError
    except (ValueError, OSError):
        sys.exit(
            "Check the policy and select a workspace path containing supported images without symlinks."
        )

    counts = {"scanned": 0, "findings": 0, "errors": 0}
    rows = []
    for path in paths:
        try:
            status = inspect(path)
        except (subprocess.SubprocessError, OSError, ValueError, KeyError, TypeError):
            counts["errors"] += 1
            status = "inspection failed"
        else:
            counts["scanned"] += 1
            counts["findings"] += status != "unknown"
        if len(rows) < 200:
            rows.append(f"| {cell(path.relative_to(root))} | {cell(status)} |")

    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
        output.writelines(f"{key}={value}\n" for key, value in counts.items())
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
        summary.write("## Image provenance\n\n")
        summary.write(", ".join(f"{value} {key}" for key, value in counts.items()))
        summary.write(
            "\n\nUnknown means no supported signal was found. Metadata can be removed or forged.\n\n"
        )
        summary.write("| Image | Embedded signals |\n| --- | --- |\n")
        summary.write("\n".join(rows) + "\n")
        if len(paths) > len(rows):
            summary.write(f"\nShowing the first {len(rows)} of {len(paths)} images.\n")
    return int(bool(counts["errors"] or (policy == "true" and counts["findings"])))


if __name__ == "__main__":
    sys.exit(main())
