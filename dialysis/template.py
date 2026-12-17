"""The road-report template given to non-technical data gatherers.

Generated from the current map (demo or a hospital's own region file), so the
'Place names' sheet always lists exactly the places staff can write.  The
.xlsx is written with the standard library only -- no extra package needed
to create or to read it back (see spreadsheet.py).
"""
import csv
import io
import zipfile
from datetime import date, time
from xml.sax.saxutils import escape

from .spreadsheet import CENTRE_COLUMNS, COLUMNS, PATIENT_COLUMNS

# Example rows matching the v2.7 demo story (19 reports).  Names are written
# exactly as they appear on the map; codes would work too.
EXAMPLE_ROWS = [
    ["Harappa", "Sahiwal", "Blocked", 45],
    ["Arifwala", "Harappa", "Blocked", 40],
    ["Yousafwala", "Okara", "Open", 10],
    ["Pakpattan", "Okara", "Open", 5],
    ["Sahiwal", "Okara", "Open", 5],
    ["Malka Hans", "Pakpattan demo centre", "Blocked", 45],
    ["Malka Hans", "Pakpattan", "Open", 25],
    ["Bunga Hayat", "Pakpattan demo centre", "Open", 5],
    ["Chak Bedi", "Pakpattan demo centre", "Open", 5],
    ["Beroon Kamalia", "Kamalia demo centre", "Open", 5],
    ["Shahpur", "Kamalia", "Unknown", ""],
    ["Shahpur", "Kamalia demo centre", "Open", 8],
    ["Qasimabad", "Sahiwal", "Open", 10],
    ["Tariq-bin-Ziad Colony", "Sahiwal", "Open", 5],
    ["Kassowal", "Chichawatni demo centre", "Open", 5],
    ["Qaboola", "Arifwala demo centre", "Open", 5],
    ["Jinnah Town Harappa", "Harappa demo centre", "Open", 5],
    ["Gogera", "Okara", "Open", 5],
    ["Noor Shah", "Yousafwala", "Open", 5],
]
EXAMPLE_DATE = date(2026, 12, 17)
EXAMPLE_TIME = time(20, 40)

def _labels(world, kind):
    return [place.get("label") or name for name, place in world.places.items()
            if place.get("kind") == kind]


def _codes(world, kind):
    return [name for name, place in world.places.items()
            if place.get("kind") == kind]


def road_instructions(world, example_count):
    """Instructions with examples from THIS region (Dadu gets Dadu names)."""
    rows = _rows(world)
    first = rows[1] if len(rows) > 1 else ["Village", "Centre"]
    return [
        ["Road reports - how to fill this sheet (no computer knowledge needed)"],
        [""],
        ["1. One row = one road you checked. Write the place names exactly as on the map"],
        [f"   (see the 'Place names' sheet), for example:  {first[0]}  ->  {first[1]}"],
        ["2. Road status: choose Open, Blocked or Unknown from the dropdown."],
        ["3. Water depth cm: how deep the water is on the road, in centimetres (e.g. 25)."],
        ["   Leave it blank if you do not know."],
        ["4. Date like 17/12/2026 (day/month/year) and Time like 8:40 PM - the time you"],
        ["   SAW the road, in Pakistan time. IMPORTANT: update the example date/time to"],
        ["   today/now, because a report is only trusted for 3 hours."],
        ["5. Reported by / Notes are optional. Timezone: leave blank for Pakistan time."],
        ["6. Save the file and send it to the coordinator (USB stick, WhatsApp file or"],
        ["   e-mail). The coordinator opens Roads > Import Excel/CSV/JSON. No internet"],
        ["   is needed at any step."],
        ["7. If one row is wrong, nothing is imported and the program names the row and"],
        ["   the problem, so it can be fixed and sent again. Old .xls files: please"],
        ["   Save As Excel Workbook (.xlsx) first."],
        [""],
        [f"The {example_count} rows already filled in are EXAMPLES for this map."],
        ["Replace them with your own reports, or edit them and update the date/time."],
    ]


def _rows(world):
    rows = [COLUMNS]
    labels = {place.get("label") or name for name, place in world.places.items()}
    if all(a in labels and b in labels for a, b, _s, _w in EXAMPLE_ROWS):
        examples = EXAMPLE_ROWS
    else:
        # A hospital's own region (e.g. Dadu): examples from ITS roads,
        # never demo place names that would fail import.
        examples = []
        for road in list(world.roads)[:12]:
            a = world.places[road["a"]].get("label") or road["a"]
            b = world.places[road["b"]].get("label") or road["b"]
            examples.append([a, b, "Open", 5])
    for a, b, status, water in examples:
        rows.append([a, b, status, water, EXAMPLE_DATE, EXAMPLE_TIME, "", "", ""])
    return rows


def template_csv(world):
    out = io.StringIO()
    writer = csv.writer(out)
    for row in _rows(world):
        writer.writerow([c.strftime("%d/%m/%Y") if isinstance(c, date)
                         else c.strftime("%I:%M %p") if isinstance(c, time) else c
                         for c in row])
    return out.getvalue().encode("utf-8-sig")     # BOM so Excel shows it nicely


def _col(index):
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def _sheet_xml(rows, widths, header=True, dropdown=False, freeze=True):
    parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
             "<sheetViews><sheetView workbookViewId=\"0\">"]
    if freeze:
        parts.append('<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>')
    parts.append("</sheetView></sheetViews><cols>")
    for i, width in enumerate(widths):
        parts.append(f'<col min="{i+1}" max="{i+1}" width="{width}" customWidth="1"/>')
    parts.append("</cols><sheetData>")
    for r, row in enumerate(rows, start=1):
        parts.append(f'<row r="{r}">')
        for c, value in enumerate(row):
            if value is None or value == "":
                continue
            ref = f"{_col(c)}{r}"
            style = ' s="1"' if header and r == 1 else ""
            if isinstance(value, date) and not isinstance(value, time):
                serial = (value - date(1899, 12, 30)).days
                parts.append(f'<c r="{ref}" s="2"><v>{serial}</v></c>')
            elif isinstance(value, time):
                fraction = (value.hour * 3600 + value.minute * 60) / 86400
                parts.append(f'<c r="{ref}" s="3"><v>{fraction:.6f}</v></c>')
            elif isinstance(value, (int, float)):
                parts.append(f'<c r="{ref}"{style}><v>{value}</v></c>')
            else:
                parts.append(f'<c r="{ref}" t="inlineStr"{style}><is><t xml:space="preserve">'
                             f'{escape(str(value))}</t></is></c>')
        parts.append("</row>")
    parts.append("</sheetData>")
    if dropdown:
        last = max(len(rows) + 200, 220)
        parts.append(
            f'<dataValidations count="1"><dataValidation type="list" allowBlank="1" '
            f'showDropDown="0" sqref="C2:C{last}">'
            '<formula1>"Open,Blocked,Unknown"</formula1></dataValidation></dataValidations>')
    parts.append("</worksheet>")
    return "".join(parts)


_STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
           '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
           '<numFmts count="2">'
           '<numFmt numFmtId="164" formatCode="dd/mm/yyyy"/>'
           '<numFmt numFmtId="165" formatCode="h:mm AM/PM"/></numFmts>'
           '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
           '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font></fonts>'
           '<fills count="3"><fill><patternFill patternType="none"/></fill>'
           '<fill><patternFill patternType="gray125"/></fill>'
           '<fill><patternFill patternType="solid"><fgColor rgb="FF14586B"/>'
           '<bgColor rgb="FF14586B"/></patternFill></fill></fills>'
           '<borders count="1"><border/></borders>'
           '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
           '<cellXfs count="4">'
           '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
           '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
           '<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
           '<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1"/>'
           '</cellXfs></styleSheet>')


def _place_rows(world):
    places = [["Place name (write this)", "Code (or this)", "Kind", "Town / area"]]
    for code, place in world.places.items():
        parent = world.places.get(place.get("parent") or "", {})
        places.append([place.get("label", code), code, place.get("kind", ""),
                       parent.get("label", "City")])
    return places


def template_xlsx(world):
    sheets = [("Road reports", _sheet_xml(_rows(world),
                                          [24, 26, 34, 16, 14, 12, 20, 24, 18],
                                          dropdown=True)),
              ("Instructions", _sheet_xml(road_instructions(world, len(_rows(world)) - 1), [95], header=False, freeze=False)),
              ("Place names", _sheet_xml(_place_rows(world), [34, 16, 14, 24]))]
    return _workbook(sheets)


def _workbook(sheets):
    workbook = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                "<sheets>" + "".join(
                    f'<sheet name="{escape(name)}" sheetId="{i+1}" r:id="rId{i+1}"/>'
                    for i, (name, _) in enumerate(sheets)) + "</sheets></workbook>")
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="rId{i+1}" Type="http://schemas.openxmlformats.org/'
                      f'officeDocument/2006/relationships/worksheet" '
                      f'Target="worksheets/sheet{i+1}.xml"/>' for i in range(len(sheets)))
            + f'<Relationship Id="rId{len(sheets)+1}" Type="http://schemas.openxmlformats.org/'
              'officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>')
    content_types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                     '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-'
                     'package.relationships+xml"/>'
                     '<Default Extension="xml" ContentType="application/xml"/>'
                     '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.'
                     'openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                     + "".join(f'<Override PartName="/xl/worksheets/sheet{i+1}.xml" '
                               'ContentType="application/vnd.openxmlformats-officedocument.'
                               'spreadsheetml.worksheet+xml"/>' for i in range(len(sheets)))
                     + '<Override PartName="/xl/styles.xml" ContentType="application/vnd.'
                       'openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>')
    root_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                 '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/'
                 'officeDocument/2006/relationships/officeDocument" '
                 'Target="xl/workbook.xml"/></Relationships>')
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", rels)
        archive.writestr("xl/styles.xml", _STYLES)
        for i, (_, xml) in enumerate(sheets):
            archive.writestr(f"xl/worksheets/sheet{i+1}.xml", xml)
    return out.getvalue()


# ------------------------------------------- patient / centre templates ----
def patient_instructions(world):
    local = [(n, pl) for n, pl in world.places.items()
             if pl.get("kind") == "village" and pl.get("parent")]
    villages = [pl.get("label") or n for n, pl in local] or _labels(world, "village") or ["your village"]
    codes = [n for n, _pl in local] or _codes(world, "village") or ["V1"]
    examples = ", ".join(villages[:3])
    return [
        ["Patients - how to fill this sheet (city registry, no computer knowledge needed)"],
        [""],
        ["1. One row = one patient. Patient code like P11 or D01 - NEVER a real name."],
        ["2. Home area/village: write the name exactly as on the map (see 'Place names'),"],
        [f"   e.g. {examples} - or a code like {codes[0]}."],
        ["3. Address/landmark and phone number help staff reach the patient in a flood."],
        ["   They are sensitive: only authorised staff see them, viewers see them masked,"],
        ["   and they are never put in the exported plan CSV. Example rows are fictional."],
        ["4. Infection group: general, hbv or hcv. Vehicle: car, rickshaw or tractor."],
        ["5. Due: today or tomorrow. Doctor approved early: yes only if a doctor approved."],
        ["6. Schedule: e.g. Mon/Wed/Fri. Most patients dialyse 2-3 times a week;"],
        ["   staff still follow up every patient every day in a crisis."],
        ["7. Save and send to the coordinator (USB/WhatsApp/e-mail). Coordinator opens"],
        ["   Patients > Import patients Excel/CSV. Works fully offline."],
        ["8. If one row is wrong, nothing is imported and the row/problem is named."],
        ["   Existing patient codes are updated; new codes are added."],
        [""],
        [f"The {len(_patient_rows(world)) - 1} rows already filled in are fictional EXAMPLES."],
        ["Replace them with your own patients before real use."],
    ]


def centre_instructions(world):
    codes = _codes(world, "centre") or ["C1"]
    labels = _labels(world, "centre") or ["your centre"]
    villages = [pl.get("label") or n for n, pl in world.places.items()
                if pl.get("kind") == "village" and pl.get("parent")] or ["your area"]
    return [
        ["Centres - how to fill this sheet (one row = one dialysis centre)"],
        [""],
        ["1. Centre code must be a centre already on the map (see 'Place names'),"],
        [f"   e.g. {', '.join(codes[:4])}. A brand-new centre location must first be"],
        ["   added to the region file with its roads, then fed here."],
        ["2. Centre name and Area place: plain words staff recognise, e.g."],
        [f"   '{labels[0]}' / '{villages[0]}'."],
        ["3. Machines: how many general / HBV / HCV machines. At least one in total."],
        ["4. Power? Water?: yes/no right now. No power or no water = centre not used."],
        ["5. Save and send to the coordinator. Coordinator opens Centres >"],
        ["   Import centres Excel/CSV. Works fully offline."],
        ["6. If one row is wrong, nothing is imported and the row/problem is named."],
        [""],
        [f"The {len(_centre_rows(world)) - 1} rows already filled in are EXAMPLES for this map."],
        ["Check machines/power/water against your real centre before importing."],
    ]


def _patient_rows(world):
    rows = [PATIENT_COLUMNS]
    if not world.patients:
        # Region with no patients yet (e.g. Dadu example): show clearly
        # fictional example rows at real places so staff see how to fill it.
        homes = [place for code, place in world.places.items()
                 if code not in world.centres][:8]
        groups = ["general", "hcv", "general", "hbv"]
        vehicles = ["car", "rickshaw", "tractor", "car"]
        for i, place in enumerate(homes, 1):
            label = place.get("label", "")
            rows.append([f"P{i:02d}", label, f"Demo house {i}, {label}",
                         f"0300-00000{i:02d}" if i % 3 else "",
                         "yes" if i % 3 else "no", groups[(i - 1) % 4],
                         vehicles[(i - 1) % 4],
                         "today" if i % 2 else "tomorrow",
                         "yes" if i % 4 == 0 else "no",
                         "Mon/Wed/Fri" if i % 2 else "Tue/Thu/Sat"])
        return rows
    for p in world.patients:
        home = world.places.get(p["home"], {}).get("label", p["home"])
        rows.append([p["id"], home, p.get("address", ""), p.get("phone_number", ""),
                     p["phone"], p["group"], p["vehicle"],
                     "today" if p["due_day"] == 0 else "tomorrow",
                     "yes" if p["early_ok"] else "no", p.get("schedule", "")])
    return rows


def _centre_rows(world):
    rows = [CENTRE_COLUMNS]
    for cid, centre in world.centres.items():
        counts = {g: sum(1 for v in centre["machines"].values() if v == g)
                  for g in ("general", "hbv", "hcv")}
        label = world.places.get(cid, {}).get("label", cid)
        rows.append([cid, label, label, counts["general"], counts["hbv"],
                     counts["hcv"], "yes" if centre["power"] else "no",
                     "yes" if centre["water"] else "no"])
    return rows


def _csv_bytes(rows):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerows(rows)
    return out.getvalue().encode("utf-8-sig")


def patient_template_csv(world):
    return _csv_bytes(_patient_rows(world))


def centre_template_csv(world):
    return _csv_bytes(_centre_rows(world))


def patient_template_xlsx(world):
    sheets = [("Patients", _sheet_xml(_patient_rows(world),
                                      [14, 24, 42, 16, 16, 15, 13, 18, 22, 16])),
              ("Instructions", _sheet_xml(patient_instructions(world), [95],
                                          header=False, freeze=False)),
              ("Place names", _sheet_xml(_place_rows(world), [34, 16, 14, 24]))]
    return _workbook(sheets)


def centre_template_xlsx(world):
    sheets = [("Centres", _sheet_xml(_centre_rows(world),
                                     [14, 34, 30, 17, 14, 14, 15, 15])),
              ("Instructions", _sheet_xml(centre_instructions(world), [95],
                                          header=False, freeze=False)),
              ("Place names", _sheet_xml(_place_rows(world), [34, 16, 14, 24]))]
    return _workbook(sheets)
