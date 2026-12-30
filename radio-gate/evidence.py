"""Summarize already-labelled bench observations. Never open a radio or store identifiers."""
import argparse
import json
import sys

CHANNELS = (6, 44, 149)
KINDS = {"camera": {"monitor_rx"}, "observer": {"action_tx", "data_tx", "hw_ack"}}


def summarize(rows):
    counts = {ch: {kind: 0 for group in KINDS.values() for kind in sorted(group)}
              for ch in CHANNELS}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"channel", "source", "kind", "count"}:
            raise ValueError("unexpected fields")
        ch, source, kind, count = (row[k] for k in ("channel", "source", "kind", "count"))
        if type(ch) is not int or ch not in counts or not isinstance(source, str) or not isinstance(kind, str):
            raise ValueError("invalid channel or event")
        if kind not in KINDS.get(source, ()) or type(count) is not int or count < 0:
            raise ValueError("invalid evidence origin or count")
        counts[ch][kind] += count
    complete = [ch for ch, values in counts.items() if all(values.values())]
    return {"status": "review_required" if complete else "incomplete",
            "channels_for_review": complete, "counts": counts}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=argparse.FileType("r"), nargs="?", default=sys.stdin)
    args = parser.parse_args()
    try:
        result = summarize(json.loads(line) for line in args.observations if line.strip())
    except ValueError:
        sys.exit("Invalid input. Use only anonymized event counts.")
    print(json.dumps(result, indent=2))
