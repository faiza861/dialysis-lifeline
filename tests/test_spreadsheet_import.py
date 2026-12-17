"""Excel/CSV road-report import for non-technical data gatherers (v2.8)."""
import base64
import io
import unittest
import zipfile
from datetime import datetime, timezone

from dialysis.planner import Planner
from dialysis.spreadsheet import (SpreadsheetError, parse_spreadsheet,
                                 rows_to_reports)
from dialysis.storage import Storage
from dialysis.template import template_csv, template_xlsx
from dialysis.world import demo_world
from tempfile import TemporaryDirectory as tempdir

HEADER = ["From place", "To place", "Road status (Open/Blocked/Unknown)",
          "Water depth cm", "Date", "Time", "Reported by (optional)",
          "Notes (optional)", "Timezone (optional)"]


class SpreadsheetImportTests(unittest.TestCase):
    def setUp(self):
        self.world = demo_world()

    def rows(self, *data):
        return rows_to_reports([HEADER, *data], self.world)

    def test_place_names_and_codes_case_insensitive(self):
        reports = self.rows(
            ["Malka Hans", "Pakpattan demo centre", "Blocked", 45,
             "17/12/2026", "8:40 PM", "Ali", "", ""],
            ["pak2", "V4", "open", "25 cm", "2026-12-17", "20:40", "", "", ""],
            ["  Harappa ", "SAHIWAL", "Closed", "", "17 Dec 2026", "8.40 pm", "", "", ""])
        self.assertEqual([(r["a"], r["b"], r["status"]) for r in reports],
                         [("PAK2", "CPAK", "blocked"), ("PAK2", "V4", "open"),
                          ("J1", "C1", "blocked")])
        # Pakistan time by default: 20:40 PKT is 15:40 UTC.
        self.assertEqual(reports[0]["reported_at"], "2026-12-17T20:40:00+05:00")
        self.assertEqual(reports[1]["water_cm"], 25.0)

    def test_timezone_column_and_status_words(self):
        reports = self.rows(["Kamalia", "Sahiwal", "Clear", 5,
                             "17/12/2026", "15:40", "", "", "UTC"])
        self.assertEqual(reports[0]["status"], "open")
        self.assertEqual(reports[0]["reported_at"], "2026-12-17T15:40:00+00:00")

    def test_bad_rows_name_row_and_problem(self):
        for data, fragment in (
                (["Nowhere", "Sahiwal", "Open", 5, "17/12/2026", "8:40 PM"], "Row 2"),
                (["Malka Hans", "Okara", "Open", 5, "17/12/2026", "8:40 PM"],
                 "no road directly"),
                (["Harappa", "Sahiwal", "Flooded-ish", 5, "17/12/2026", "8:40 PM"],
                 "must be Open, Blocked or Unknown"),
                (["Harappa", "Sahiwal", "Open", 5, "12/17/2026", "8:40 PM"], "date"),
                (["Harappa", "Sahiwal", "Open", "deep", "17/12/2026", "8:40 PM"],
                 "water depth")):
            with self.assertRaises(SpreadsheetError) as caught:
                self.rows(data)
            self.assertIn(fragment, str(caught.exception))
            self.assertIn("Nothing was imported", str(caught.exception))

    def test_missing_headings_explained(self):
        with self.assertRaises(SpreadsheetError) as caught:
            rows_to_reports([["a", "b"], ["J1", "C1"]], self.world)
        self.assertIn("Missing", str(caught.exception))

    def test_template_xlsx_and_csv_round_trip(self):
        for name, data in (("road_reports_template.xlsx", template_xlsx(self.world)),
                           ("road_reports_template.csv", template_csv(self.world))):
            reports = parse_spreadsheet(name, data, self.world)
            self.assertEqual(len(reports), 19, name)
            self.assertEqual(reports[5]["a"], "PAK2")
            self.assertEqual(reports[5]["status"], "blocked")

    def test_csv_semicolon_and_bom(self):
        text = ("From place;To place;Road status;Water depth cm;Date;Time\n"
                "Harappa;Sahiwal;Blocked;45;17/12/2026;8:40 PM\n")
        reports = parse_spreadsheet("r.csv", text.encode("utf-8-sig"), self.world)
        self.assertEqual(reports[0]["status"], "blocked")

    def test_xls_refused_with_advice(self):
        with self.assertRaises(SpreadsheetError) as caught:
            parse_spreadsheet("old.xls", b"junk", self.world)
        self.assertIn("Save As", str(caught.exception))

    def test_formula_and_macro_and_size_guards(self):
        # A formula cell in an otherwise valid workbook is refused by name.
        data = template_xlsx(self.world)
        archive = zipfile.ZipFile(io.BytesIO(data))
        sheet = archive.read("xl/worksheets/sheet1.xml").decode()
        sheet = sheet.replace("<v>45</v>", "<f>40+5</f><v>45</v>", 1)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as new:
            for item in archive.infolist():
                new.writestr(item.filename,
                             sheet if item.filename.endswith("sheet1.xml")
                             else archive.read(item.filename))
        with self.assertRaises(SpreadsheetError) as caught:
            parse_spreadsheet("r.xlsx", out.getvalue(), self.world)
        self.assertIn("formula", str(caught.exception))
        # Macro workbook refused.
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as new:
            for item in archive.infolist():
                new.writestr(item.filename, archive.read(item.filename))
            new.writestr("xl/vbaProject.bin", b"macro")
        with self.assertRaises(SpreadsheetError) as caught:
            parse_spreadsheet("r.xlsx", out.getvalue(), self.world)
        self.assertIn("macros", str(caught.exception))
        # Oversized file refused before parsing.
        with self.assertRaises(SpreadsheetError):
            parse_spreadsheet("r.xlsx", b"x" * 2_000_001, self.world)

    def test_import_file_merge_newest_wins_all_or_nothing(self):
        with tempdir() as folder:
            planner = Planner(Storage(folder),
                              now_fn=lambda: datetime(2026, 12, 17, 16, 0,
                                                      tzinfo=timezone.utc))
            count, changed = planner.import_file(
                "road_reports_template.xlsx", template_xlsx(self.world))
            self.assertEqual((count, changed), (19, 19))
            # Same file again: nothing newer, nothing changes.
            self.assertEqual(planner.import_file(
                "road_reports_template.csv", template_csv(self.world)), (19, 0))
            bad = template_csv(self.world).replace(b"Malka Hans", b"Nowhere Town")
            with self.assertRaises(SpreadsheetError):
                planner.import_file("bad.csv", bad)
            self.assertEqual(len(planner.storage.load_reports()), 19)

    def test_import_via_api_base64(self):
        import http.client
        import json as _json
        import threading
        from dialysis.server import make_server
        with tempdir() as folder:
            planner = Planner(Storage(folder),
                              now_fn=lambda: datetime(2026, 12, 17, 16, 0,
                                                      tzinfo=timezone.utc))
            server = make_server(planner, "127.0.0.1", 0, quiet=True)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            try:
                def call(method, path, body=None):
                    conn = http.client.HTTPConnection("127.0.0.1", server.server_port,
                                                      timeout=10)
                    headers = {"Host": f"127.0.0.1:{server.server_port}"}
                    data = None
                    if body is not None:
                        data = _json.dumps(body)
                        headers["Content-Type"] = "application/json"
                    conn.request(method, path, body=data, headers=headers)
                    resp = conn.getresponse(); payload = resp.read(); conn.close()
                    return resp.status, payload
                status, payload = call("POST", "/api/reports/import", dict(
                    filename="road_reports_template.xlsx",
                    content_base64=base64.b64encode(
                        template_xlsx(self.world)).decode()))
                self.assertEqual(status, 200)
                self.assertIn("19 road reports imported, 19 roads changed",
                              _json.loads(payload)["message"])
                status, payload = call("GET", "/api/road-reports-template.xlsx")
                self.assertEqual(status, 200)
                self.assertTrue(payload.startswith(b"PK"))
                status, payload = call("GET", "/api/road-reports-template.csv")
                self.assertEqual(status, 200)
                self.assertIn(b"From place", payload)
            finally:
                server.shutdown(); server.server_close()


if __name__ == "__main__":
    unittest.main()
