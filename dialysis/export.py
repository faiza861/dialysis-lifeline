"""Export the plan to CSV (opens in Excel)."""
import csv
import io

COLUMNS = ["patient_id", "status", "infection_group", "centre", "machine", "day",
           "start_time", "outward_route", "outward_minutes", "return_route",
           "return_minutes", "total_travel_minutes", "follow_up_call",
           "reason_if_not_placed"]

# Excel treats a cell starting with one of these as a formula
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")

STATUS_TEXT = {
    "approved": "APPROVED by staff",
    "suggested": "SUGGESTED - not yet approved",
    "unplaced": "NOT PLACED - contact staff",
    "approval_invalid": "NOT PLACED - earlier approval no longer valid, review",
}


def safe_cell(value):
    """Stop spreadsheet formula injection by prefixing risky text with a quote."""
    text = "" if value is None else str(value)
    return "'" + text if text.startswith(_FORMULA_STARTS) else text


def plan_to_csv(rows):
    """rows: the patient rows produced by Planner.plan(). Returns CSV text."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for r in rows:
        placed = r["status"] in ("approved", "suggested")
        writer.writerow([safe_cell(v) for v in [
            r["id"], STATUS_TEXT[r["status"]], r["group"],
            r["centre"] if placed else "", r["machine"] if placed else "",
            r["day"] if placed else "", r["clock"] if placed else "",
            " > ".join(r["route"]) if placed else "",
            r["out_minutes"] if placed else "",
            " > ".join(r["back"]) if placed else "",
            r["back_minutes"] if placed else "",
            r["minutes"] if placed else "",
            r["call"], "" if placed else "; ".join(r["why"])]])
    return out.getvalue()
