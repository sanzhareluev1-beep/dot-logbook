# DOT Logbook

**Local-first CSV analysis for automotive diagnostic logs.** An independent, open-source utility for workshop technicians, DIY mechanics and developers to inspect recorded time-series data without uploading it to a server.

## Why?

Different diagnostic tools export different CSV logs. Reviewing raw numbers in a spreadsheet can hide sampling gaps, missing readings and extreme values. DOT Logbook accepts a small documented format and produces a standalone graphical report and structured JSON summary, without communicating with a vehicle or modifying any ECU.

## Quick start

Requires Python 3.10+; no third-party packages.

```sh
python logbook.py examples/synthetic_drive.csv --out sample-report
```

Open `sample-report/report.html` in a browser. `summary.json` contains the same numeric statistics and the full list of sampling gaps for scripts.

Windows users may substitute `py -3` for `python`.

### Input

UTF-8 CSV, header row, time in **elapsed seconds**, strictly increasing and non-negative. Other columns are numeric signals using the units in the headers; blank samples are allowed. The example is **synthetic**, not a recording from a real vehicle.

```csv
time_s,rpm,coolant_c,battery_v
0,800,22,13.7
1,810,23,13.8
2,1250,24,
```

Export from your diagnostic application, convert timestamp formats to seconds and rename the time column or pass an option. No particular scanner or ECU compatibility is claimed.

```sh
python logbook.py drive.csv --time-column seconds --delimiter ";" --gap-seconds 2 --out drive-report
```

Comma, semicolon and tab separators are supported; semicolon CSV can use decimal commas. Files above 25 MiB, 100,000 rows or 64 columns are rejected; the tool rejects malformed input and non-finite numbers instead of silently converting them. Each output directory must be new to avoid overwriting reports.

### Report meaning

Minimum, maximum, arithmetic mean and population standard deviation are calculated across valid samples, **not** time weighted. Missing samples are counted explicitly. By default gaps are intervals greater than 3× the median of the observed positive intervals; you can select a different threshold. A sample gap can reflect normal logger behavior, not a vehicle fault. Charts preserve per-bin extremes and never join points across gaps, so spikes are not silently averaged away. This is descriptive analysis, not a diagnosis, repair recommendation, ECU tuner or a live diagnostic interface.

### Development

```sh
python -m unittest discover -s tests -v
```

The files contain no confidential vendor data or proprietary hardware designs. Reports remain on the user's device unless the user shares them. Actual logs may contain sensitive information, so redact them before sharing. Please use synthetic or anonymized data when reporting issues.

### Project status

Initial v0.1.0 implementation; tested against synthetic data only. Real-world CSV export fixtures, documentation translations and maintenance contributions are welcome. Future priorities: documented import adapters and comparison reports that do not change source data.

License: MIT. See LICENSE.

[Русская инструкция](README.ru.md)
