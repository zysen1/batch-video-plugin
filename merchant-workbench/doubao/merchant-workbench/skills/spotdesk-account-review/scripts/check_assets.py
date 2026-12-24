"""Check only the named CSV and its local asset references, relative to the CSV."""
import argparse
import csv
import sys
from pathlib import Path


def check(table, root, column):
    root = root.resolve(strict=True)
    table = table.resolve(strict=True)
    if root not in table.parents or not table.is_file():
        raise ValueError("排期文件应在本次交付目录内")
    count = 0
    errors = []
    with table.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream)
        if column not in (rows.fieldnames or []):
            raise ValueError("请指定正确的素材路径列名")
        for index, row in enumerate(rows, 2):
            value = (row.get(column) or "").strip()
            if not value:
                continue
            count += 1
            try:
                path = (table.parent / value).resolve()
                if root not in path.parents or not path.is_file() or not path.stat().st_size:
                    errors.append(index)
            except (ValueError, OSError, RuntimeError):
                errors.append(index)
    return count, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("schedule", type=Path)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--column", default="asset_path")
    args = parser.parse_args()
    count, errors = check(args.schedule, args.root, args.column)
    print("核验素材引用", count, "条，缺失、空文件或越界的记录行", errors)
    sys.exit(int(bool(errors) or count == 0))
