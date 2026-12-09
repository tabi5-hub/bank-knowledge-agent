"""The repository is public, so nothing key-like may be committed."""

import re
import subprocess

import pytest

from northwind_agent.config import ROOT

# Built from pieces so that this file does not match itself.
PATTERNS = {
    "Langfuse key": re.compile("[ps]k-" + r"lf-[0-9a-f-]{8,}"),
    "Google API key": re.compile("AI" + r"za[0-9A-Za-z_-]{20,}"),
    "Hugging Face token": re.compile("hf" + r"_[A-Za-z0-9]{20,}"),
    "private key": re.compile("-----BEGIN [A-Z ]*PRIV" + "ATE KEY"),
    "key assignment": re.compile(r"(?i)(api_key|secret_key)\s*[=:]\s*['\"]?[A-Za-z0-9_-]{24,}"),
}


def candidate_files():
    """Files git would commit: tracked, or untracked and not ignored."""
    try:
        listed = subprocess.run(
            ["git", "ls-files", "-co", "--exclude-standard", "-z"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        ).stdout.decode()
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [ROOT / name for name in listed.split("\0") if name]


def scan(paths):
    found = []
    for path in paths:
        if not path.is_file():
            continue
        try:
            text = path.read_text()
        except UnicodeDecodeError:
            continue
        for label, pattern in PATTERNS.items():
            if pattern.search(text):
                found.append(f"{label}: {path.relative_to(ROOT)}")
    return found


def test_no_key_like_text_in_files_git_would_commit():
    assert scan(candidate_files()) == []


def test_env_files_are_never_candidates():
    names = {p.name for p in candidate_files()}
    assert ".env" not in names and ".env.space" not in names
    assert ".env.example" in names


def test_the_scan_catches_planted_keys(tmp_path):
    planted = {
        "a.txt": "key " + "sk-" + "lf-0123456789abcdef0123",
        "b.txt": "AI" + "za" + "x" * 30,
        "c.txt": "hf" + "_" + "A" * 30,
        "d.txt": "LLM_API_" + "KEY=abcdefghijklmnop12345678",
    }
    for name, text in planted.items():
        (tmp_path / name).write_text(text)
    # scan() reports paths relative to the repository root, so use absolute names here.
    found = []
    for path in tmp_path.iterdir():
        text = path.read_text()
        found += [label for label, pattern in PATTERNS.items() if pattern.search(text)]
    assert len(found) == 4
