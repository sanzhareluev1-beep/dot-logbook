"""DOT Logbook: an offline, read-only time-series CSV inspection tool."""
from __future__ import annotations
import argparse
import csv
import html
import json
import math
import statistics
import sys
from pathlib import Path

VERSION = "0.1.0"
MAX_ROWS = 100_000
MAX_COLUMNS = 64
MAX_BYTES = 25 * 1024 * 1024


def number(value: str, delimiter: str) -> float:
    value = value.strip()
    if delimiter == ";":
        value = value.replace(",", ".")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("non-finite number")
    return result


def load_csv(path: Path, time_column: str = "time_s", delimiter: str = ","):
    """Load strictly ascending elapsed seconds and numeric sensors; blank values are missing."""
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("CSV exceeds 25 MiB")
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, delimiter=delimiter, strict=True)
        headers = next(reader, None)
        if not headers:
            raise ValueError("CSV has no header")
        headers = [h.strip() for h in headers]
        if not 2 <= len(headers) <= MAX_COLUMNS or len(set(headers)) != len(headers) or not all(headers):
            raise ValueError("Expected 2–64 distinct, non-empty column names")
        if time_column not in headers:
            raise ValueError(f"Time column {time_column!r} not found")
        position = headers.index(time_column)
        sensors = {h: [] for h in headers if h != time_column}
        times = []
        for row in reader:
            line = reader.line_num
            if not row or not any(v.strip() for v in row):
                continue
            if len(row) != len(headers):
                raise ValueError(f"Line {line}: expected {len(headers)} values; got {len(row)}")
            if len(times) >= MAX_ROWS:
                raise ValueError("CSV exceeds 100,000 samples")
            try:
                t = number(row[position], delimiter)
                if t < 0 or (times and t <= times[-1]):
                    raise ValueError("time must be non-negative and strictly increasing")
                if times and not math.isfinite(t - times[-1]):
                    raise ValueError("time interval too large")
                values = {h: number(v, delimiter) if v.strip() else None
                          for h, v in zip(headers, row) if h != time_column}
            except ValueError as exc:
                raise ValueError(f"Line {line}: {exc}") from exc
            times.append(t)
            for h, v in values.items():
                sensors[h].append(v)
    if not times:
        raise ValueError("CSV contains no samples")
    return times, sensors


def analyze(times, sensors, gap_seconds: float | None = None):
    if gap_seconds is not None and (not math.isfinite(gap_seconds) or gap_seconds <= 0):
        raise ValueError("gap threshold must be positive and finite")
    intervals = [b-a for a, b in zip(times, times[1:])]
    median_interval = statistics.median(intervals) if intervals else None
    threshold = gap_seconds if gap_seconds is not None else (median_interval * 3 if median_interval else None)
    if threshold is not None and not math.isfinite(threshold):
        raise ValueError("gap threshold overflow")
    gaps = [{"from_s": a, "to_s": b, "duration_s": b-a}
            for a, b in zip(times, times[1:]) if threshold is not None and b-a > threshold]
    metrics = {}
    for name, values in sensors.items():
        valid = [v for v in values if v is not None]
        # Scale before averaging and calculating deviation to avoid overflow on large finite inputs.
        scale = max((abs(v) for v in valid), default=0.0)
        scaled = [v/scale for v in valid] if scale else [0.0 for v in valid]
        mean = statistics.fmean(scaled) * scale if valid else None
        stdev = statistics.pstdev(scaled) * scale if valid else None
        metrics[name] = {
            "valid_samples": len(valid), "missing_samples": len(values)-len(valid),
            "minimum": min(valid) if valid else None, "maximum": max(valid) if valid else None,
            "mean": mean, "population_stdev": stdev,
        }
    return {"schema_version": 1, "samples": len(times), "start_s": times[0], "end_s": times[-1],
            "duration_s": times[-1]-times[0], "median_interval_s": median_interval,
            "gap_threshold_s": threshold, "gap_count": len(gaps), "gaps": gaps, "metrics": metrics}


def fmt(value):
    return "—" if value is None else f"{value:.6g}"


def plot_svg(times, values, threshold):
    """A bounded point chart preserving local extrema in each screen-width bucket."""
    valid = [v for v in values if v is not None]
    if not valid:
        return '<p class="empty">No numeric samples.</p>'
    low, high = min(valid), max(valid)
    scale = max(abs(low), abs(high), 1)
    lo, hi = low/scale, high/scale
    span = times[-1]-times[0]
    buckets = {}
    for t, v in zip(times, values):
        if v is None:
            continue
        bucket = min(799, int((t-times[0])/span * 799)) if span else 0
        pair = buckets.get(bucket)
        if pair is None:
            buckets[bucket] = [v, v]
        else:
            pair[0] = min(pair[0], v)
            pair[1] = max(pair[1], v)
    def y(v):
        return 168 - (v/scale-lo)/(hi-lo)*144 if hi != lo else 96
    marks = []
    # Missing intervals are shaded; points are not joined across gaps or missing samples.
    for bucket, (a, b) in buckets.items():
        x = 30 + bucket / 799 * 800
        marks.append(f'<line x1="{x:.2f}" x2="{x:.2f}" y1="{y(a):.2f}" y2="{y(b):.2f}" stroke="#4ddbc7" stroke-width="2" stroke-linecap="round"/>')
    bands = []
    if threshold and span:
        for a, b in zip(times, times[1:]):
            if b-a > threshold:
                x = 30+(a-times[0])/span*800
                w = (b-a)/span*800
                bands.append(f'<rect x="{x:.2f}" y="24" width="{w:.2f}" height="144" fill="#f59e0b" opacity=".16"/>')
    return f'<svg viewBox="0 0 860 202" role="img" aria-label="Time series plotted as extrema per horizontal pixel"><rect x="30" y="24" width="800" height="144" rx="5" fill="#111b2c"/><line x1="30" y1="96" x2="830" y2="96" stroke="#354359" stroke-dasharray="4 5"/><g>{"".join(bands)}{"".join(marks)}</g><g fill="#a6b9cf" font-size="11"><text x="30" y="16">{fmt(high)}</text><text x="30" y="183">{fmt(low)}</text><text x="30" y="198">{fmt(times[0])}s</text><text x="830" y="198" text-anchor="end">{fmt(times[-1])}s</text></g></svg>'


def render_html(times, sensors, report):
    esc = html.escape
    cards = []
    for name, values in sensors.items():
        m = report["metrics"][name]
        stats = "".join(f'<div><small>{label}</small><strong>{fmt(m[key])}</strong></div>' for label,key in
                         [("MIN","minimum"),("MAX","maximum"),("MEAN","mean"),("STD DEV","population_stdev"),("MISSING","missing_samples")])
        cards.append(f'<section><h2>{esc(name)}</h2><div class="stats">{stats}</div>{plot_svg(times, values, report["gap_threshold_s"])}</section>')
    gap_rows = "".join(f"<tr><td>{fmt(g['from_s'])}</td><td>{fmt(g['to_s'])}</td><td>{fmt(g['duration_s'])}</td></tr>" for g in report["gaps"][:1000])
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:">
<title>DOT Logbook | Offline report</title>
<style>
:root{{--bg:#0a1020;--card:#172338;--text:#f1f6ff;--dim:#a6b9cf;--accent:#4ddbc7}} *{{box-sizing:border-box}}
body{{background:var(--bg);color:var(--text);font:16px system-ui,sans-serif;margin:0}} main{{max-width:1040px;margin:auto;padding:36px 18px}}
.eyebrow{{color:var(--accent);letter-spacing:.18em;font-size:12px;font-weight:750}} h1{{font-size:clamp(28px,6vw,50px);margin:10px 0}}h2{{margin:0 0 16px;font-size:20px;overflow-wrap:anywhere}}
p{{color:var(--dim);line-height:1.5}} section{{background:var(--card);border:1px solid #2c3b53;border-radius:16px;margin:16px 0;padding:20px}}
.stats{{display:grid;grid-template-columns:repeat(auto-fit,minmax(108px,1fr));gap:10px}}
.stats div{{background:#101b2b;padding:12px;border-radius:9px}}small{{color:var(--dim);display:block;font-size:11px;letter-spacing:.07em}}
strong{{font-size:19px;display:block;margin-top:5px;overflow-wrap:anywhere}}svg{{display:block;width:100%;height:auto;margin-top:16px}}
table{{width:100%;border-collapse:collapse}}th,td{{text-align:left;padding:8px;border-bottom:1px solid #354359}} .empty{{padding:12px}}
</style>
<main><div class="eyebrow">DOT LOGBOOK / {VERSION} / OFFLINE</div><h1>Diagnostic log report</h1><p>Numeric summary of the imported data. This report does not diagnose a vehicle or recommend repairs. Amber marks indicate sampling gaps; points are never interpolated.</p>
<section><div class="stats"><div><small>SAMPLES</small><strong>{report["samples"]}</strong></div><div><small>DURATION (S)</small><strong>{fmt(report["duration_s"])}</strong></div><div><small>MEDIAN INTERVAL (S)</small><strong>{fmt(report["median_interval_s"])}</strong></div><div><small>GAPS</small><strong>{report["gap_count"]}</strong></div><div><small>GAP THRESHOLD (S)</small><strong>{fmt(report["gap_threshold_s"])}</strong></div></div></section>
{"".join(cards)}<section><h2>Sampling gaps</h2><p>First 1,000 shown; all listed in JSON.</p><table><thead><tr><th>From (s)</th><th>To (s)</th><th>Duration (s)</th></tr></thead><tbody>{gap_rows}</tbody></table></section><p>DOT Logbook • No external resources or network requests.</p></main></html>"""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=Path)
    parser.add_argument("--out", type=Path, required=True, help="new directory for report.html and summary.json")
    parser.add_argument("--time-column", default="time_s")
    parser.add_argument("--delimiter", choices=[",", ";", "tab"], default=",")
    parser.add_argument("--gap-seconds", type=float)
    args = parser.parse_args(argv)
    try:
        times, sensors = load_csv(args.csv_file, args.time_column, "\t" if args.delimiter == "tab" else args.delimiter)
        report = analyze(times, sensors, args.gap_seconds)
        output = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False)
        document = render_html(times, sensors, report)
        args.out.mkdir(parents=True, exist_ok=False)
        (args.out/"summary.json").write_text(output+"\n", encoding="utf-8")
        (args.out/"report.html").write_text(document, encoding="utf-8")
    except (OSError, ValueError, UnicodeError, OverflowError, csv.Error) as exc:
        print(f"DOT Logbook: {exc}", file=sys.stderr)
        return 1
    print(f"Saved {args.out/'report.html'} and {args.out/'summary.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
