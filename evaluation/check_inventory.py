"""Validate a non-actionable inventory from the native Mac probe."""
import json
import sys
from zero_core.upstream.freefall_table import parse_table


def check(data):
    table = parse_table(data)
    if table.table != "mac-inventory" or len(table) != len(data["elements"]):
        raise ValueError("unexpected inventory")
    for item in data["elements"]:
        if (item.get("enabled") is not False or item.get("role") != "application"
                or type(item.get("front")) is not bool or
                item.get("label") != f'Application {item["n"]}'):
            raise ValueError("unexpected row")
    front = sum(row["front"] for row in data["elements"])
    if front > 1:
        raise ValueError("ambiguous foreground")
    return len(table), front


if __name__ == "__main__":
    counts = check(json.loads(sys.stdin.buffer.read(65536)))
    if sys.argv[1:] == ["--fixture"] and counts != (3, 1):
        raise SystemExit("fixture mismatch")
    print("applications=%d foreground=%d" % counts)
