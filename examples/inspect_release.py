"""Inspect the original FDA release and verify saved AWS results without AWS access."""
import json
import hashlib
from decimal import Decimal
from datetime import datetime
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def read_report(name):
    return json.loads((ROOT / "results" / f"{name}.json").read_text())


def canonical_rows(rows):
    def normalize(value):
        if isinstance(value, (int, float)):
            return str(Decimal(str(value)).normalize())
        if isinstance(value, str) and value.replace(".", "", 1).isdigit():
            return str(Decimal(value).normalize())
        return str(value)
    return sorted(tuple(normalize(v) for v in row) for row in rows)


def main():
    archive = ROOT / "drug-shortages-0001-of-0001.json.zip"
    with ZipFile(archive) as source:
        data = json.loads(source.read(source.namelist()[0]))
    rows = data["results"]
    observed = data["meta"]["last_updated"]
    assert data["meta"]["results"]["total"] == len(rows)

    seen, duplicates = {}, []
    for line, row in enumerate(rows, 1):
        digest = hashlib.sha256(json.dumps(row, sort_keys=True).encode()).hexdigest()
        if digest in seen:
            duplicates.append((seen[digest], line))
        else:
            seen[digest] = line
    initial, replay = read_report("loaded"), read_report("replay")
    athena = read_report("pharma_snapshots")
    counts = initial["reconcile"][0]
    assert initial["day"] == replay["day"] == observed
    assert initial["state"] == "loaded" and replay["state"] == "replay"
    assert counts == replay["reconcile"][0]
    assert counts[2] == len(rows) and counts[5] == len(duplicates)
    assert counts[2] == counts[3] + counts[4] + counts[5]
    assert counts[10:13] == [len(rows), counts[3], counts[3]]
    assert sum(int(r[1]) for r in athena[1]["rows"][1:]) == counts[3]

    print("FDA release")
    print(f"  Date: {observed}")
    print(f"  Raw source records: {len(rows):,}")
    print(f"  ZIP SHA-256: {hashlib.sha256(archive.read_bytes()).hexdigest()}")
    print("\nStaging example")
    for kept, duplicate in duplicates:
        row = rows[kept - 1]
        print(f"  Identical source rows: {kept} and {duplicate}")
        print(f"  Drug: {row['generic_name']}")
        print(f"  Package NDC: {row['package_ndc']}")
        print(f"  Source date: {row['initial_posting_date']}")
        print(f"  Normalized date: {datetime.strptime(row['initial_posting_date'], '%m/%d/%Y').date()}")
        print(f"  The loader keeps row {kept}; row {duplicate} is logged as duplicate.")
    print("\nRecorded AWS warehouse load")
    print(f"  Raw staging: {counts[10]:,}")
    print(f"  Clean staging: {counts[11]:,}")
    print(f"  Warehouse facts: {counts[12]:,}")
    print(f"  Rejected: {counts[4]}; exact duplicates: {counts[5]}")
    print(f"  Initial versions: {counts[6]:,}")
    assert replay["controlled_then_rolled_back"] == [0, 1, counts[3] - 1]
    print("  Replay: fact count unchanged")
    print("  Controlled change: rolled back")

    comparisons = 0
    for report in (initial, replay):
        pg = report["queries"]
        expected = [[r[:3] for r in pg[0]], report["statuses"], pg[1], pg[2], pg[3], pg[4]]
        for i, pg_rows in enumerate(expected):
            aws_rows = athena[i]["rows"][1:]
            if i == 1:
                assert all(r[1] == r[2] for r in aws_rows)
                aws_rows = [r[:2] for r in aws_rows]
            assert canonical_rows(pg_rows) == canonical_rows(aws_rows)
            comparisons += 1
    print("\nRecorded Athena query results")
    for status, presentations, _ in athena[1]["rows"][1:]:
        print(f"  {status}: {int(presentations):,}")
    print(f"  {comparisons} of {comparisons} saved cross-engine comparisons match")
    print(f"  Query time: {sum(q['ms'] for q in athena) / 1000:.3f} s")
    print(f"  Data scanned: {sum(q['bytes'] for q in athena):,} bytes")
    print("\nOffline inspection complete. No AWS services were called.")


if __name__ == "__main__":
    main()
