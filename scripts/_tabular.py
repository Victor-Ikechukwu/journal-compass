"""Read CSV or XLSX exports whose header row may not be the first line (JCR, Scopus, MJL exports)."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path


def _rows(path: Path):
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        from openpyxl import load_workbook
        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        for row in ws.iter_rows(values_only=True):
            yield ["" if v is None else str(v).strip() for v in row]
        wb.close()
        return
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace")
    sample = text[:20000]
    delim = ";" if sample.count(";") > sample.count(",") and sample.count(";") > sample.count("\t") else \
        "\t" if sample.count("\t") > sample.count(",") else ","
    csv.field_size_limit(10**7)
    yield from csv.reader(io.StringIO(text), delimiter=delim)


def read_table(path: str | Path, must_have=("issn",)) -> list[dict]:
    """Rows as dicts, using the first row whose cells contain every `must_have` substring as header."""
    path = Path(path)
    header, out = None, []
    for row in _rows(path):
        cells = [c.strip() for c in row]
        if header is None:
            low = " | ".join(c.lower() for c in cells)
            if all(m in low for m in must_have):
                header = cells
            continue
        if not any(cells):
            continue
        out.append(dict(zip(header, cells)))
    if header is None:
        raise SystemExit(f"{path}: no header row containing {must_have}")
    return out


def find_col(header: list[str], *needles: str, exclude: tuple = ()) -> str | None:
    for h in header:
        lh = h.lower()
        if all(n in lh for n in needles) and not any(x in lh for x in exclude):
            return h
    return None


def norm_issn(v) -> str | None:
    v = str(v or "").strip().upper().replace("-", "")
    return f"{v[:4]}-{v[4:]}" if re.fullmatch(r"\d{7}[\dX]", v) else None


def num(v) -> float | None:
    s = str(v or "").strip().replace(",", "")
    if s.lower() in ("", "n/a", "na", "-", "not available"):
        return None
    try:
        return float(s)
    except ValueError:
        return None
