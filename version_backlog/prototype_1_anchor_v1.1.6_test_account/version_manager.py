"""
Scholar.AI Version & Backlog Manager
Maintains a complete historical backlog of all project files (v0.0, v0.1, v0.2, v0.3...)
and logs every code or structural modification to CHANGELOG.md and version_backlog/version_log.json.
"""
import os
import json
import shutil
import datetime
from typing import List

ROOT_DIR = os.path.dirname(os.path.abspath(__file__))
BACKLOG_DIR = os.path.join(ROOT_DIR, "version_backlog")
LOG_JSON_PATH = os.path.join(BACKLOG_DIR, "version_log.json")
CHANGELOG_MD_PATH = os.path.join(ROOT_DIR, "CHANGELOG.md")

EXCLUDE_DIRS = {"version_backlog", "__pycache__", ".git", ".venv", "venv", "node_modules"}
EXCLUDE_FILES = {"scholar_ai.db", ".env"}  # Exclude raw secrets/binary DB from source backlog


def get_all_tracked_files() -> List[str]:
    """Returns relative paths of all source/config files in the project."""
    tracked = []
    for dirpath, dirnames, filenames in os.walk(ROOT_DIR):
        dirnames[:] = [d for d in dirnames if d not in EXCLUDE_DIRS]
        for fname in filenames:
            if fname in EXCLUDE_FILES or fname.endswith(".pyc"):
                continue
            full_path = os.path.join(dirpath, fname)
            rel_path = os.path.relpath(full_path, ROOT_DIR).replace("\\", "/")
            tracked.append(rel_path)
    return sorted(tracked)


def create_version_snapshot(
    version: str,
    label: str,
    changed_files: List[str],
    summary: str,
    details: List[str]
) -> str:
    """
    Copies specified files (or all tracked files) into version_backlog/<version>_<label>/
    and records the change in version_log.json.
    """
    os.makedirs(BACKLOG_DIR, exist_ok=True)
    folder_name = f"{version}_{label}" if label else version
    snapshot_dir = os.path.join(BACKLOG_DIR, folder_name)
    os.makedirs(snapshot_dir, exist_ok=True)

    archived_files = []
    for rel_path in changed_files:
        src = os.path.join(ROOT_DIR, rel_path.replace("/", os.sep))
        if os.path.exists(src):
            dst = os.path.join(snapshot_dir, rel_path.replace("/", os.sep))
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            archived_files.append(rel_path)

    # Load or initialize version_log.json
    history = []
    if os.path.exists(LOG_JSON_PATH):
        with open(LOG_JSON_PATH, "r", encoding="utf-8") as f:
            history = json.load(f)

    entry = {
        "version": version,
        "folder": f"version_backlog/{folder_name}",
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "summary": summary,
        "changed_files": archived_files,
        "details": details
    }
    history = [h for h in history if h["version"] != version]
    history.append(entry)

    with open(LOG_JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=2)

    return snapshot_dir
