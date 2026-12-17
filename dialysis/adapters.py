"""Adapter seams for a hospital adopting this prototype.

The planner core (knowledge rules -> route search -> CSP scheduling ->
independent verification) does not care where its inputs come from. A hospital
can keep that core and replace only these edges with its own systems:

  PatientSource     -> your patient list (EHR export, spreadsheet, API)
  RoadReportSource  -> your road/flood reports (staff app, authority feed)
  TravelTimeModel   -> your travel-time estimator (must return minutes)
  FollowUpModel     -> your follow-up prompt (advisory only, see below)

These are typing Protocols: any object with the right methods fits, no
inheritance needed. The built-in implementations are: region files +
storage.py (patients/reports), ml.py (both models, synthetic demo data).

Safety contract for any replacement:
  * A travel-time model may only estimate minutes. It must never mark a road
    usable: trust/depth rules in knowledge.py decide that.
  * A follow-up model is advisory only. It may prompt a phone call; it must
    never decide who is treated or override a safety rule.
  * Unknown/stale data must stay unknown/stale. Adapters must not invent
    "open" roads, sessions or approvals.
See docs/HOSPITAL_ADOPTION.md for the full checklist.
"""
from typing import Protocol, runtime_checkable


@runtime_checkable
class PatientSource(Protocol):
    def load_patients(self) -> list:
        """Patients as dicts: id, home, group, vehicle, due_day, early_ok, phone."""
        ...


@runtime_checkable
class RoadReportSource(Protocol):
    def load_reports(self) -> dict:
        """Road reports keyed by road, each with status and reported_at."""
        ...


@runtime_checkable
class TravelTimeModel(Protocol):
    def predict(self, rows):
        """Estimated minutes per road row (km, water_cm, rain_mm, vehicle)."""
        ...


@runtime_checkable
class FollowUpModel(Protocol):
    def predict_follow_up(self, row) -> str:
        """'Yes'/'No' follow-up-call prompt for one patient row. Advisory only."""
        ...
