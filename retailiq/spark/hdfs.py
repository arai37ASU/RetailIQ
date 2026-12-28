"""Folders in HDFS, and moving files in and out of it.

    landing/          raw CSV files, exactly as they arrived
    clean/            cleaned Parquet, the last version that passed every check
    clean_previous/   the version before it, kept so a bad release can be undone
    clean_staging/    a version still being written and checked
    summary/          daily totals made from clean/

This talks to HDFS over its web interface, so no Hadoop installation is needed here.
"""

import shutil
from pathlib import Path

import fsspec

from retailiq import config

LANDING, CLEAN, STAGING, PREVIOUS, SUMMARY = (
    f"{config.HDFS_ROOT}/{name}"
    for name in ("landing", "clean", "clean_staging", "clean_previous", "summary"))


def connect():
    return fsspec.filesystem("webhdfs", host=config.HDFS_HOST, port=9870, user="spark",
                             skip_instance_cache=True)


def remove(fs, path: str) -> None:
    if fs.exists(path):
        fs.rm(path, recursive=True)


def upload(fs, folder: Path, tables: list[str]) -> dict[str, int]:
    """Copy the raw CSV files into landing. Returns each file's size in bytes."""
    missing = [name for name in tables if not (folder / f"{name}.csv").exists()]
    if missing:
        raise FileNotFoundError(f"no raw file in {folder} for: {', '.join(missing)}")
    fs.makedirs(LANDING, exist_ok=True)
    sizes = {}
    for name in tables:
        source, target = folder / f"{name}.csv", f"{LANDING}/{name}.csv"
        # Written under another name first, so a broken upload is never read as a table.
        remove(fs, f"{target}.part")
        fs.put_file(str(source), f"{target}.part")
        sizes[name] = fs.info(f"{target}.part")["size"]
        if sizes[name] != source.stat().st_size:
            raise OSError(f"{name}.csv: HDFS has {sizes[name]} bytes, expected {source.stat().st_size}")
        remove(fs, target)
        fs.mv(f"{target}.part", target)
    return sizes


def promote(fs) -> None:
    """Make the staged tables the current ones, keeping the version they replace."""
    if not fs.exists(STAGING):
        raise FileNotFoundError(f"nothing to publish in {STAGING}")
    remove(fs, PREVIOUS)
    if fs.exists(CLEAN):
        fs.mv(CLEAN, PREVIOUS)
    fs.mv(STAGING, CLEAN)


def download(fs, source: str, target: Path) -> int:
    """Replace a local folder with the Parquet files of an HDFS one. Returns the file count."""
    part = target.with_name(target.name + ".part")
    shutil.rmtree(part, ignore_errors=True)
    files = [path for path in fs.find(source) if path.endswith(".parquet")]
    if not files:
        raise FileNotFoundError(f"HDFS has no Parquet files under {source}")
    for path in files:
        local = part / path.split(source, 1)[1].lstrip("/")
        local.parent.mkdir(parents=True, exist_ok=True)
        fs.get_file(path, str(local))
    shutil.rmtree(target, ignore_errors=True)
    part.rename(target)
    return len(files)
