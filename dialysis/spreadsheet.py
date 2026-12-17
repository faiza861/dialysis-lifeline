"""Excel (.xlsx) and CSV road-report import for non-technical data gatherers.

Road data is often collected by people who are comfortable with a spreadsheet
but not with JSON.  They fill in plain columns --

    From place | To place | Road status | Water depth cm | Date | Time |
    Reported by (optional) | Notes (optional) | Timezone (optional)

-- using place NAMES as shown on the map ("Malka Hans", "Pakpattan demo
centre") or codes ("PAK2", "CPAK"), then send the file to the coordinator
(USB stick, WhatsApp file, e-mail) who imports it on the Roads page.  It all
works offline: this module uses only the Python standard library (an .xlsx
file is a zip of XML), so no new package has to be installed.

Safety rules are unchanged: the whole file is checked first and NOTHING is
imported if any row is wrong (all-or-nothing), the newest report for a road
wins, and a road is only trusted when reported open within the last 3 hours.
Dates are read as Pakistan time unless a Timezone column says otherwise.
Macros are refused and formulas are never run.
"""
import csv
import io
import math
import re
import zipfile
from datetime import date, datetime, time, timedelta, timezone
from xml.etree import ElementTree as ET

from . import config
from .world import road_key

MAX_IMPORT_BYTES = 2_000_000        # largest spreadsheet we will open
MAX_UNCOMPRESSED_BYTES = 12_000_000  # zip-bomb guard
MAX_ZIP_ENTRIES = 200
MAX_ROWS = 2_000                    # data rows (the demo has 93 roads)
MAX_COLUMNS = 32
MAX_CELL_CHARS = 2_000

COLUMNS = ["From place", "To place", "Road status (Open/Blocked/Unknown)",
           "Water depth cm", "Date", "Time", "Reported by (optional)",
           "Notes (optional)", "Timezone (optional)"]
_HEADER_ALIASES = {
    "from place": "from", "from": "from", "start place": "from", "place a": "from", "a": "from",
    "to place": "to", "to": "to", "end place": "to", "place b": "to", "b": "to",
    "road status": "status", "status": "status",
    "road status open blocked unknown": "status",
    "water depth cm": "water", "water cm": "water", "water depth": "water", "water": "water",
    "date": "date", "report date": "date",
    "time": "time", "report time": "time",
    "reported by": "by", "reported by optional": "by", "reporter": "by", "name": "by",
    "notes": "notes", "notes optional": "notes", "note": "notes", "remarks": "notes",
    "timezone": "tz", "timezone optional": "tz", "time zone": "tz",
}
_STATUS_WORDS = {
    "open": "open", "clear": "open", "passable": "open", "yes": "open", "ok": "open",
    "blocked": "blocked", "closed": "blocked", "block": "blocked", "no": "blocked",
    "flooded": "blocked", "impassable": "blocked",
    "unknown": "unknown", "not sure": "unknown", "unsure": "unknown", "?": "unknown",
    "no report": "unknown",
}
try:                                    # Pakistan time (UTC+5, no daylight saving now)
    from zoneinfo import ZoneInfo
    DEFAULT_TZ = ZoneInfo("Asia/Karachi")
except Exception:                       # pragma: no cover - very old Python/tzdata
    DEFAULT_TZ = timezone(timedelta(hours=5), "PKT")


class SpreadsheetError(ValueError):
    """The file cannot be imported; the message is written for a human."""


def _norm(text):
    """'  Malka   Hans ' -> 'malka hans'; 'Pakpattan demo centre' stays words."""
    text = re.sub(r"[^a-z0-9]+", " ", str(text).strip().lower())
    return re.sub(r"\s+", " ", text).strip()


def place_lookup(world):
    """Map every accepted spelling (code or map name) to the place code."""
    lookup = {}
    for code, place in world.places.items():
        lookup[_norm(code)] = code
        label = place.get("label") or code
        lookup.setdefault(_norm(label), code)
        # "Pakpattan demo centre" is also accepted as "Pakpattan centre"
        lookup.setdefault(_norm(label.replace(" demo centre", " centre")), code)
    return lookup


def _tzinfo(name, row_no):
    if name is None or str(name).strip() == "":
        return DEFAULT_TZ
    text = str(name).strip()
    if text.lower() in ("asia/karachi", "pkt", "pakistan", "pakistan time"):
        return DEFAULT_TZ
    if text.upper() in ("UTC", "GMT", "Z"):
        return timezone.utc
    match = re.fullmatch(r"(?:UTC|GMT)?\s*([+-])(\d{1,2})(?::?(\d{2}))?", text, re.I)
    if match:
        sign = 1 if match.group(1) == "+" else -1
        return timezone(sign * timedelta(hours=int(match.group(2)),
                                         minutes=int(match.group(3) or 0)))
    try:
        from zoneinfo import ZoneInfo
        return ZoneInfo(text)
    except Exception:
        raise SpreadsheetError(
            f"Row {row_no}: timezone '{text}' is not understood. Leave it blank for "
            "Pakistan time, or write Asia/Karachi, UTC or +05:00.") from None


def _parse_date(value, row_no):
    """Excel date cell / '17/12/2026' (day first) / '2026-12-17' / '17 Dec 2026'."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return _excel_serial_to_datetime(value).date()
    text = str(value or "").strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d", "%d %b %Y", "%d %B %Y",
                "%d/%m/%y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise SpreadsheetError(
        f"Row {row_no}: date '{text}' is not understood. Write it like 17/12/2026 "
        "(day/month/year) or 2026-12-17.")


def _parse_time(value, row_no):
    """Excel time cell / '8:40 PM' / '20:40' / '8.40 pm'."""
    if isinstance(value, datetime):
        return value.time()
    if isinstance(value, time):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        fraction = value - math.floor(value)
        seconds = round(fraction * 86400)
        return time(seconds // 3600 % 24, seconds % 3600 // 60, seconds % 60)
    text = str(value or "").strip().lower().replace(".", ":")
    for fmt in ("%I:%M %p", "%I:%M%p", "%H:%M", "%H:%M:%S", "%I %p"):
        try:
            return datetime.strptime(text, fmt).time()
        except ValueError:
            continue
    raise SpreadsheetError(
        f"Row {row_no}: time '{value}' is not understood. Write it like 8:40 PM or 20:40.")


def _excel_serial_to_datetime(serial):
    # Excel day 1 = 1900-01-01, with the famous fake 1900-02-29 at serial 60.
    base = datetime(1899, 12, 31)
    days = int(serial)
    if days >= 60:
        days -= 1
    return base + timedelta(days=days, seconds=round((serial - int(serial)) * 86400))


def rows_to_reports(rows, world):
    """Spreadsheet rows (first row = headings) -> report dicts for merge_reports.

    Raises SpreadsheetError naming the row and the problem; nothing is
    imported unless every row is good.
    """
    rows = [r for r in rows if any(c is not None and str(c).strip() != "" for c in r)]
    if not rows:
        raise SpreadsheetError("The file is empty. Fill in the template sheet and try again.")
    if len(rows) - 1 > MAX_ROWS:
        raise SpreadsheetError(f"The file has more than {MAX_ROWS} report rows; split it up.")
    header = {}
    for index, cell in enumerate(rows[0][:MAX_COLUMNS]):
        key = _HEADER_ALIASES.get(_norm(cell)) if cell is not None else None
        if key and key not in header:
            header[key] = index
    missing = [name for name, key in (("From place", "from"), ("To place", "to"),
                                      ("Road status", "status"), ("Date", "date"),
                                      ("Time", "time")) if key not in header]
    if missing:
        raise SpreadsheetError(
            "The first row must have these headings: " + " | ".join(COLUMNS[:6]) +
            f". Missing: {', '.join(missing)}. Please use the template file.")
    lookup = place_lookup(world)
    road_keys = {road_key(r["a"], r["b"]) for r in world.roads}
    examples = ", ".join(sorted({p.get("label", c) for c, p in list(world.places.items())[:6]}))
    reports, errors = [], []
    for offset, row in enumerate(rows[1:], start=2):
        def cell(key):
            index = header.get(key)
            return row[index] if index is not None and index < len(row) else None
        try:
            codes = []
            for key, words in (("from", "From place"), ("to", "To place")):
                raw = cell(key)
                code = lookup.get(_norm(raw)) if raw is not None else None
                if code is None:
                    raise SpreadsheetError(
                        f"Row {offset}: {words} '{raw}' is not a place on the map. "
                        f"Use a name from the 'Place names' sheet, e.g. {examples}, "
                        "or a code like PAK2.")
                codes.append(code)
            if road_key(*codes) not in road_keys:
                a, b = (world.places[c].get("label", c) for c in codes)
                raise SpreadsheetError(
                    f"Row {offset}: there is no road directly from {a} to {b} on the map. "
                    "Check the two place names (a road joins neighbouring places).")
            status = _STATUS_WORDS.get(_norm(cell("status")))
            if status is None:
                raise SpreadsheetError(
                    f"Row {offset}: road status '{cell('status')}' must be "
                    "Open, Blocked or Unknown.")
            when = datetime.combine(_parse_date(cell("date"), offset),
                                    _parse_time(cell("time"), offset),
                                    tzinfo=_tzinfo(cell("tz"), offset))
            report = dict(a=codes[0], b=codes[1], status=status,
                          reported_at=when.isoformat())
            water = cell("water")
            if water is not None and str(water).strip() != "":
                if isinstance(water, str):
                    water = water.strip().lower().removesuffix("cm").strip()
                    try:
                        water = float(water)
                    except ValueError:
                        raise SpreadsheetError(
                            f"Row {offset}: water depth '{cell('water')}' must be a number "
                            "of centimetres, e.g. 25, or left blank.") from None
                if isinstance(water, bool) or not isinstance(water, (int, float)) \
                        or not math.isfinite(water) \
                        or not 0 <= water <= config.MAX_WATER_REPORT_CM:
                    raise SpreadsheetError(
                        f"Row {offset}: water depth must be between 0 and "
                        f"{config.MAX_WATER_REPORT_CM} cm.")
                report["water_cm"] = float(water)
            reports.append(report)
        except SpreadsheetError as error:
            errors.append(str(error))
            if len(errors) >= 5:
                break
    if errors:
        raise SpreadsheetError("Nothing was imported. Please fix: " + " ".join(errors))
    if not reports:
        raise SpreadsheetError("No report rows were found under the headings.")
    return reports


# ------------------------------------------------------------------ CSV ----

def parse_csv(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = data.decode("cp1252")     # Excel on Windows often saves this
        except UnicodeDecodeError:
            raise SpreadsheetError("That CSV file could not be read as text.") from None
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    if len(rows) > MAX_ROWS + 1:
        raise SpreadsheetError(f"The file has more than {MAX_ROWS} report rows; split it up.")
    for row in rows:
        if len(row) > MAX_COLUMNS or any(len(c) > MAX_CELL_CHARS for c in row):
            raise SpreadsheetError("A cell in that CSV file is far too large.")
    return rows


# ----------------------------------------------------------------- XLSX ----

_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
_DATE_FORMAT_IDS = set(range(14, 23)) | set(range(27, 37)) | {45, 46, 47, 50, 57}


def _xml(archive, name):
    try:
        return ET.fromstring(archive.read(name))
    except KeyError:
        return None
    except ET.ParseError:
        raise SpreadsheetError("That Excel file is damaged and could not be read.") from None


def _date_style_indexes(archive):
    """Style indexes whose number format is a date/time, so serials become dates."""
    styles = _xml(archive, "xl/styles.xml")
    if styles is None:
        return set()
    custom = {}
    for fmt in styles.findall(".//m:numFmt", _NS):
        code = re.sub(r'"[^"]*"|\[[^\]]*\]', "", fmt.get("formatCode", "")).lower()
        if re.search(r"[ymdhs]", code) and not re.search(r"[#0?e%]", code.replace("yyyy", "")):
            custom[int(fmt.get("numFmtId"))] = True
    indexes = set()
    xfs = styles.find("m:cellXfs", _NS)
    if xfs is not None:
        for index, xf in enumerate(xfs.findall("m:xf", _NS)):
            fmt_id = int(xf.get("numFmtId", "0"))
            if fmt_id in _DATE_FORMAT_IDS or fmt_id in custom:
                indexes.add(index)
    return indexes


def parse_xlsx(data):
    """First/'Road reports' sheet of an .xlsx file -> rows of plain values.

    Standard library only.  Macros are refused, formulas are never run (a
    formula cell is an error asking for a typed value), and zip size, entry
    count, row and cell limits guard against zip bombs.
    """
    if len(data) > MAX_IMPORT_BYTES:
        raise SpreadsheetError("That Excel file is too large (over 2 MB).")
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise SpreadsheetError(
            "That is not a readable .xlsx file. In Excel use File > Save As > "
            "Excel Workbook (.xlsx). Old .xls files are not supported.") from None
    infos = archive.infolist()
    if len(infos) > MAX_ZIP_ENTRIES or \
            sum(i.file_size for i in infos) > MAX_UNCOMPRESSED_BYTES:
        raise SpreadsheetError("That Excel file is too large or damaged.")
    names = {i.filename for i in infos}
    if any("vbaProject" in n or n.endswith(".bin") and "macro" in n.lower()
           for n in names):
        raise SpreadsheetError(
            "That workbook contains macros, so it was refused. Please save a copy "
            "as .xlsx without macros and import that.")
    workbook = _xml(archive, "xl/workbook.xml")
    if workbook is None:
        raise SpreadsheetError("That is not an Excel workbook (.xlsx).")
    rels = {}
    rel_root = _xml(archive, "xl/_rels/workbook.xml.rels")
    if rel_root is not None:
        for rel in rel_root:
            rels[rel.get("Id")] = rel.get("Target", "")
    sheets = []
    for sheet in workbook.findall(".//m:sheet", _NS):
        target = rels.get(sheet.get(f"{{{_NS['r']}}}id"), "")
        path = target.lstrip("/")
        if not path.startswith("xl/"):
            path = "xl/" + path
        sheets.append((sheet.get("name", ""), path))
    if not sheets:
        raise SpreadsheetError("That Excel file has no sheets.")
    # Prefer the template's sheet, else the first sheet that is not instructions.
    chosen = next((s for s in sheets if _norm(s[0]) in
                   ("road reports", "reports", "patients", "centres", "centers")),
                  next((s for s in sheets if _norm(s[0]) not in
                        ("instructions", "place names", "places")), sheets[0]))
    shared = []
    shared_root = _xml(archive, "xl/sharedStrings.xml")
    if shared_root is not None:
        for item in shared_root.findall("m:si", _NS):
            shared.append("".join(t.text or "" for t in item.findall(".//m:t", _NS)))
    date_styles = _date_style_indexes(archive)
    sheet_root = _xml(archive, chosen[1])
    if sheet_root is None:
        raise SpreadsheetError("That Excel file is damaged and could not be read.")
    rows = []
    for row_el in sheet_root.findall(".//m:sheetData/m:row", _NS):
        row = []
        for cell in row_el.findall("m:c", _NS):
            ref = cell.get("r", "")
            letters = re.match(r"([A-Z]+)", ref)
            column = 0
            if letters:
                for ch in letters.group(1):
                    column = column * 26 + (ord(ch) - 64)
                column -= 1
            if column >= MAX_COLUMNS:
                raise SpreadsheetError("That sheet has too many columns.")
            while len(row) <= column:
                row.append(None)
            if cell.find("m:f", _NS) is not None:
                raise SpreadsheetError(
                    f"Cell {ref} contains a formula. Formulas are never run here; "
                    "please type the value itself (e.g. Open, 25, 17/12/2026).")
            kind = cell.get("t")
            value_el = cell.find("m:v", _NS)
            if kind == "inlineStr":
                value = "".join(t.text or "" for t in cell.findall(".//m:is/m:t", _NS))
            elif value_el is None or value_el.text is None:
                value = None
            elif kind == "s":
                index = int(value_el.text)
                value = shared[index] if 0 <= index < len(shared) else None
            elif kind in ("str", "e"):
                value = value_el.text
            elif kind == "b":
                value = value_el.text == "1"
            else:
                try:
                    number = float(value_el.text)
                except ValueError:
                    value = value_el.text
                else:
                    style = cell.get("s")
                    if style is not None and int(style) in date_styles and number > 0:
                        value = _excel_serial_to_datetime(number)
                    else:
                        value = int(number) if number == int(number) else number
            if isinstance(value, str) and len(value) > MAX_CELL_CHARS:
                raise SpreadsheetError("A cell in that Excel file is far too large.")
            row[column] = value
        rows.append(row)
        if len(rows) > MAX_ROWS + 50:
            raise SpreadsheetError(f"The file has more than {MAX_ROWS} report rows; split it up.")
    return rows


def parse_spreadsheet(filename, data, world):
    """Dispatch on file type; returns report dicts ready for merge_reports."""
    name = (filename or "").lower()
    if len(data) > MAX_IMPORT_BYTES:
        raise SpreadsheetError("That file is too large (over 2 MB).")
    if name.endswith(".xlsx"):
        return rows_to_reports(parse_xlsx(data), world)
    if name.endswith(".csv"):
        return rows_to_reports(parse_csv(data), world)
    if name.endswith(".xls"):
        raise SpreadsheetError(
            "Old .xls files are not supported. In Excel use File > Save As > "
            "Excel Workbook (.xlsx), then import that.")
    raise SpreadsheetError(
        "Please import an Excel (.xlsx), CSV (.csv) or JSON (.json) file.")


# ------------------------------------------------- patients / centres ----
# v2.9: non-technical staff feed the city registry from Excel/CSV too.
# Same guards as road reports: all-or-nothing, row errors named, macros
# refused, formulas never run. Place names match the map (or codes).

PATIENT_COLUMNS = ["Patient code", "Home area/village", "Address/landmark",
                   "Phone number", "Can phone? (yes/no)", "Infection group",
                   "Vehicle", "Due (today/tomorrow)",
                   "Doctor approved early? (yes/no)", "Schedule"]
CENTRE_COLUMNS = ["Centre code", "Centre name", "Area place",
                  "General machines", "HBV machines", "HCV machines",
                  "Power? (yes/no)", "Water? (yes/no)"]

_PATIENT_ALIASES = {
    "patient code": "id", "code": "id", "patient": "id", "id": "id",
    "home area village": "home", "home village": "home", "home area": "home",
    "village": "home", "area": "home", "home": "home",
    "address landmark": "address", "address": "address",
    "landmark": "landmark", "phone number": "phone_number", "phone no": "phone_number",
    "can phone yes no": "phone", "can phone": "phone", "phone reachable": "phone",
    "infection group": "group", "group": "group", "vehicle": "vehicle",
    "due today tomorrow": "due", "due": "due", "due day": "due",
    "doctor approved early yes no": "early", "doctor approved early": "early",
    "early approved": "early", "schedule": "schedule", "days": "schedule",
}
_CENTRE_ALIASES = {
    "centre code": "id", "center code": "id", "code": "id", "centre": "id",
    "centre name": "name", "center name": "name", "name": "name",
    "area place": "area", "area": "area", "place": "area", "city area": "area",
    "general machines": "general", "hbv machines": "hbv", "hcv machines": "hcv",
    "power yes no": "power", "power": "power", "has power": "power",
    "water yes no": "water", "water": "water", "has water": "water",
}


def _header_map(rows, aliases, required, columns, what):
    rows = [r for r in rows if any(c is not None and str(c).strip() != "" for c in r)]
    if not rows:
        raise SpreadsheetError("The file is empty. Fill in the template sheet and try again.")
    if len(rows) - 1 > MAX_ROWS:
        raise SpreadsheetError(f"The file has more than {MAX_ROWS} rows; split it up.")
    header = {}
    for index, cell in enumerate(rows[0][:MAX_COLUMNS]):
        key = aliases.get(_norm(cell)) if cell is not None else None
        if key and key not in header:
            header[key] = index
    missing = [name for name, key in required if key not in header]
    if missing:
        raise SpreadsheetError(
            f"The first row must have these headings: {' | '.join(columns)}. "
            f"Missing: {', '.join(missing)}. Please use the {what} template file.")
    return rows, header


def _yes_no(value, row_no, what, default=None):
    if value is None or str(value).strip() == "":
        if default is not None:
            return default
        raise SpreadsheetError(f"Row {row_no}: {what} must be yes or no.")
    if isinstance(value, bool):
        return value
    word = _norm(value)
    if word in ("yes", "y", "true", "1"):
        return True
    if word in ("no", "n", "false", "0"):
        return False
    raise SpreadsheetError(f"Row {row_no}: {what} '{value}' must be yes or no.")


def _text(value):
    return "" if value is None else str(value).strip()


def rows_to_patients(rows, world):
    """Spreadsheet rows -> patient dicts (validated again by planner)."""
    rows, header = _header_map(
        rows, _PATIENT_ALIASES,
        [("Patient code", "id"), ("Home area/village", "home")],
        PATIENT_COLUMNS, "patient")
    lookup = place_lookup(world)
    villages = set(world.villages())
    patients, errors, seen = [], [], set()
    for offset, row in enumerate(rows[1:], start=2):
        def cell(key):
            i = header.get(key)
            return row[i] if i is not None and i < len(row) else None
        try:
            pid = _text(cell("id")).upper()
            if not re.fullmatch(r"[A-Z]\d{2,4}", pid):
                raise SpreadsheetError(
                    f"Row {offset}: patient code '{cell('id')}' must look like P11 or D01 "
                    "(one letter + digits, never a real name).")
            if pid in seen:
                raise SpreadsheetError(f"Row {offset}: patient code {pid} appears twice.")
            seen.add(pid)
            home = lookup.get(_norm(cell("home")))
            if home is None or home not in villages:
                raise SpreadsheetError(
                    f"Row {offset}: home area/village '{cell('home')}' is not a village/area "
                    "on the map. Use a name from the 'Place names' sheet, e.g. Gulistan, "
                    "or a code like SAH4.")
            group = _norm(cell("group")) or "general"
            if group not in config.GROUPS:
                raise SpreadsheetError(
                    f"Row {offset}: infection group '{cell('group')}' must be general, hbv or hcv.")
            vehicle = _norm(cell("vehicle")) or "car"
            if vehicle not in config.VEHICLES:
                raise SpreadsheetError(
                    f"Row {offset}: vehicle '{cell('vehicle')}' must be "
                    f"{', '.join(config.VEHICLES)}.")
            due_word = _norm(cell("due")) or "today"
            if due_word in ("today", "0"):
                due = 0
            elif due_word in ("tomorrow", "1"):
                due = 1
            else:
                raise SpreadsheetError(
                    f"Row {offset}: due '{cell('due')}' must be today or tomorrow.")
            address = _text(cell("address"))
            landmark = _text(cell("landmark"))
            if landmark and landmark not in address:
                address = f"{address} (landmark: {landmark})" if address else landmark
            patients.append(dict(
                id=pid, home=home, group=group, vehicle=vehicle, due_day=due,
                phone="yes" if _yes_no(cell("phone"), offset, "Can phone?", True) else "no",
                early_ok=_yes_no(cell("early"), offset, "Doctor approved early?", False),
                address=address, landmark=landmark,
                phone_number=_text(cell("phone_number")),
                schedule=_text(cell("schedule"))))
        except SpreadsheetError as error:
            errors.append(str(error))
            if len(errors) >= 5:
                break
    if errors:
        raise SpreadsheetError("Nothing was imported. Please fix: " + " ".join(errors))
    if not patients:
        raise SpreadsheetError("No patient rows were found under the headings.")
    return patients


def rows_to_centres(rows, world):
    """Spreadsheet rows -> {centre: profile} plus power/water status."""
    rows, header = _header_map(
        rows, _CENTRE_ALIASES,
        [("Centre code", "id"), ("Centre name", "name"), ("Area place", "area")],
        CENTRE_COLUMNS, "centre")
    lookup = place_lookup(world)
    profiles, status, errors = {}, {}, []
    for offset, row in enumerate(rows[1:], start=2):
        def cell(key):
            i = header.get(key)
            return row[i] if i is not None and i < len(row) else None
        try:
            cid = lookup.get(_norm(cell("id"))) or _text(cell("id")).upper()
            if cid not in world.centres:
                raise SpreadsheetError(
                    f"Row {offset}: centre code '{cell('id')}' is not a centre on the map "
                    f"({', '.join(sorted(world.centres))}). A brand-new centre location "
                    "must first be added to the region file with its roads.")
            if cid in profiles:
                raise SpreadsheetError(f"Row {offset}: centre {cid} appears twice.")
            area_code = lookup.get(_norm(cell("area")))
            if area_code is None:
                raise SpreadsheetError(
                    f"Row {offset}: area place '{cell('area')}' is not a place on the map. "
                    "Use a name from the 'Place names' sheet or a code.")
            machines, n = {}, 0
            for group in config.GROUPS:
                raw = cell(group)
                if raw is None or str(raw).strip() == "":
                    count = 0
                else:
                    try:
                        count = int(float(raw)) if not isinstance(raw, bool) else -1
                    except (TypeError, ValueError):
                        count = -1
                if count < 0 or count > 50:
                    raise SpreadsheetError(
                        f"Row {offset}: {group} machines '{raw}' must be a number 0-50.")
                for _ in range(count):
                    n += 1
                    machines[f"{cid}-M{n}"] = group
            if not machines:
                raise SpreadsheetError(
                    f"Row {offset}: centre {cid} needs at least one machine "
                    "(general, HBV or HCV).")
            profiles[cid] = dict(name=_text(cell("name"))[:120],
                                 area=_text(cell("area"))[:120],
                                 machines=machines)
            status[cid] = dict(
                power=_yes_no(cell("power"), offset, "Power?", True),
                water=_yes_no(cell("water"), offset, "Water?", True),
                machines_down=[])
        except SpreadsheetError as error:
            errors.append(str(error))
            if len(errors) >= 5:
                break
    if errors:
        raise SpreadsheetError("Nothing was imported. Please fix: " + " ".join(errors))
    if not profiles:
        raise SpreadsheetError("No centre rows were found under the headings.")
    return profiles, status


def parse_registry_spreadsheet(filename, data, world, kind):
    """kind: 'patients' or 'centres'. Excel/CSV only, same guards."""
    name = (filename or "").lower()
    if len(data) > MAX_IMPORT_BYTES:
        raise SpreadsheetError("That file is too large (over 2 MB).")
    if name.endswith(".xlsx"):
        rows = parse_xlsx(data)
    elif name.endswith(".csv"):
        rows = parse_csv(data)
    elif name.endswith(".xls"):
        raise SpreadsheetError(
            "Old .xls files are not supported. In Excel use File > Save As > "
            "Excel Workbook (.xlsx), then import that.")
    else:
        raise SpreadsheetError("Please import an Excel (.xlsx) or CSV (.csv) file.")
    return rows_to_patients(rows, world) if kind == "patients" \
        else rows_to_centres(rows, world)
