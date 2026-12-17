"""Patient validation, local storage and CSV export."""
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

from dialysis.export import COLUMNS, plan_to_csv, safe_cell
from dialysis.storage import Storage
from dialysis.validation import ValidationError, validate_patient, validate_patient_list
from dialysis.world import demo_patients, demo_world

VILLAGES = demo_world().villages()


def good(**changes):
    p = dict(id="P13", home="V1", group="general", due_day=0, early_ok=False,
             vehicle="car", phone="yes", address="", landmark="",
             phone_number="", schedule="")
    p.update(changes)
    return p


def errors_for(raw, **kw):
    with_error = None
    try:
        validate_patient(raw, VILLAGES, **kw)
    except ValidationError as e:
        with_error = e.fields
    return with_error


class PatientValidation(unittest.TestCase):
    def test_valid_patient_is_accepted_and_id_normalised(self):
        self.assertEqual(validate_patient(good(id=" p13 "), VILLAGES)["id"], "P13")

    def test_each_bad_field_gets_its_own_message(self):
        bad = good(id="Ali Khan", home="J1", group="flu", due_day=2,
                   early_ok="yes", vehicle="boat", phone="maybe")
        self.assertEqual(set(errors_for(bad)),
                         {"id", "home", "group", "due_day", "early_ok", "vehicle", "phone"})

    def test_real_looking_names_are_rejected_as_ids(self):
        for name in ("Ali", "P1", "P12345", "", "P01; DROP", None, 7):
            self.assertIn("id", errors_for(good(id=name)), name)

    def test_junction_and_centre_are_not_valid_homes(self):
        self.assertIn("home", errors_for(good(home="J1")))
        self.assertIn("home", errors_for(good(home="C1")))

    def test_booleans_and_numbers_cannot_be_faked(self):
        self.assertIn("due_day", errors_for(good(due_day=True)))
        self.assertIn("due_day", errors_for(good(due_day=1.0)))
        self.assertIn("due_day", errors_for(good(due_day="1")))
        self.assertIn("early_ok", errors_for(good(early_ok=1)))
        self.assertIn("early_ok", errors_for(good(early_ok="true")))

    def test_missing_and_unexpected_fields(self):
        raw = good()
        del raw["vehicle"]
        raw["name"] = "Real Person"
        self.assertEqual(set(errors_for(raw)), {"vehicle", "name"})

    def test_duplicate_id_rejected_unless_editing_that_patient(self):
        self.assertIn("id", errors_for(good(id="P01"), taken_ids={"P01"}))
        self.assertIsNone(errors_for(good(id="P01"), taken_ids={"P01"}, editing="P01"))

    def test_non_object_input(self):
        self.assertIn("_", errors_for([1, 2]))

    def test_list_limits_and_duplicates(self):
        with self.assertRaises(ValidationError):
            validate_patient_list([good(), good()], VILLAGES)
        with self.assertRaises(ValidationError):
            validate_patient_list("nope", VILLAGES)

    def test_demo_patients_are_all_valid(self):
        self.assertEqual(len(validate_patient_list(demo_patients(), VILLAGES)), 20)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "data"          # does not exist yet
        self.store = Storage(self.dir)

    def tearDown(self):
        self.tmp.cleanup()

    def test_defaults_when_nothing_saved(self):
        self.assertEqual(len(self.store.load_patients()), 20)
        self.assertEqual(self.store.load_reports(), {})
        self.assertEqual(self.store.load_approvals(), {})

    def test_patients_survive_a_restart(self):
        patients = self.store.load_patients() + [good()]
        self.store.save_patients(patients)
        again = Storage(self.dir).load_patients()          # a "new program run"
        self.assertEqual(again, patients)

    def test_saved_file_is_labelled_fictional_and_no_temp_file_is_left(self):
        self.store.save_patients(demo_patients())
        saved = json.loads((self.dir / "patients.json").read_text(encoding="utf-8"))
        self.assertIn("FICTIONAL", saved["notice"])
        self.assertEqual(list(self.dir.glob("*.tmp")), [])

    def test_corrupt_file_is_kept_aside_with_a_warning_and_defaults_load(self):
        self.dir.mkdir()
        (self.dir / "patients.json").write_text("{ not json", encoding="utf-8")
        self.assertEqual(len(self.store.load_patients()), 20)
        self.assertTrue(self.store.warnings)
        self.assertEqual(len(list(self.dir.glob("patients.json.corrupt-*"))), 1)
        self.assertFalse((self.dir / "patients.json").exists())

    def test_invalid_patient_in_saved_file_quarantines_the_file(self):
        self.store.save_patients([good(group="flu")])
        self.assertEqual(len(self.store.load_patients()), 20)
        self.assertTrue(self.store.warnings)

    def test_bad_approvals_and_reports_files_are_handled(self):
        self.dir.mkdir()
        (self.dir / "approvals.json").write_text('{"approvals": {"P01": 5}}', encoding="utf-8")
        (self.dir / "reports.json").write_text('{"reports": {"V1-J1": {"a": 1}}}', encoding="utf-8")
        self.assertEqual(self.store.load_approvals(), {})
        self.assertEqual(self.store.load_reports(), {})
        self.assertEqual(len(self.store.warnings), 2)

    def test_reset_removes_saved_data(self):
        self.store.save_patients([good()])
        self.store.reset()
        self.assertEqual(len(self.store.load_patients()), 20)


def sample_rows():
    placed = dict(id="P01", status="suggested", group="general", centre="C1",
                  machine="C1-M1", day="Today", clock="08:00", time="Today 08:00",
                  route=["V1", "J1", "C1"], back=["C1", "J1", "V1"], minutes=63.3,
                  out_minutes=31.7, back_minutes=31.6, call="No", why=[])
    unplaced = dict(id="P03", status="unplaced", group="general", call="Yes",
                    why=["C1: no trusted open road", "C2: closed"])
    return [placed, unplaced]


class CsvExport(unittest.TestCase):
    def parse(self, rows):
        return list(csv.DictReader(io.StringIO(plan_to_csv(rows))))

    def test_columns_and_both_routes(self):
        out = self.parse(sample_rows())
        self.assertEqual(list(out[0]), COLUMNS)
        self.assertEqual(out[0]["outward_route"], "V1 > J1 > C1")
        self.assertEqual(out[0]["return_route"], "C1 > J1 > V1")
        self.assertIn("SUGGESTED", out[0]["status"])

    def test_unplaced_patients_show_reasons_not_a_slot(self):
        row = self.parse(sample_rows())[1]
        self.assertIn("NOT PLACED", row["status"])
        self.assertEqual(row["centre"], "")
        self.assertIn("C1: no trusted open road; C2: closed", row["reason_if_not_placed"])

    def test_formula_injection_is_neutralised(self):
        for evil in ("=1+1", "+cmd", "-2", "@SUM(A1)"):
            self.assertTrue(safe_cell(evil).startswith("'"))
        self.assertEqual(safe_cell("C1 > J1"), "C1 > J1")
        self.assertEqual(safe_cell(None), "")


if __name__ == "__main__":
    unittest.main()
