"""Print the medians in benchmarks/results.jsonl as Markdown tables.

python -m benchmarks.summarize
"""

import json
from collections import defaultdict
from pathlib import Path
from statistics import median

times, failed, files, peaks = defaultdict(list), set(), {}, {}
for line in (Path(__file__).parent / "results.jsonl").read_text().splitlines():
    row = json.loads(line)
    key = (row["test"], row.get("choice") or row.get("engine"), row["size"])
    if "error" in row:
        failed.add(key)
        continue
    times[key].append(row["seconds"])
    if "files" in row:
        files[key] = row["files"]
    if "peak_mb" in row:
        peaks[key] = row["peak_mb"]

sizes = sorted({size for _, _, size in times}, key=lambda size: int(size[:-1]))
print("| Step | " + " | ".join(sizes) + " |\n|" + " --- |" * (len(sizes) + 1))
for test, engine in [("clean", "pandas"), ("clean", "spark"), ("upload", "spark"),
                     ("checks", "spark"), ("summary", "duckdb"), ("summary", "spark")]:
    cells = []
    for size in sizes:
        key = (test, engine, size)
        cells.append("did not finish" if key in failed else
                     f"{median(times[key]):.1f} s" if key in times else "")
    print(f"| {test}, {engine} | " + " | ".join(cells) + " |")
print("\npandas peak memory:", {size: f"{mb:,} MB" for (_, _, size), mb in peaks.items()})

print("\n| Test | Choice | Median | Range | Files |\n| --- | --- | --- | --- | --- |")
for key, taken in times.items():
    if key[0] not in ("clean", "upload", "checks", "summary"):
        print(f"| {key[0]} | {key[1]} | {median(taken):.2f} s | {min(taken):.2f} to "
              f"{max(taken):.2f} s | {files.get(key, '')} |")
