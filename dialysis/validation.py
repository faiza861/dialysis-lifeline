"""Input validation for patient records.

Every value that comes from the browser or from a saved file passes through
here before the planner sees it. All problems are collected at once so the
form can show every message together.
"""
import re

from . import config

PATIENT_FIELDS = ("id", "home", "group", "due_day", "early_ok", "vehicle", "phone",
                  "address", "landmark", "phone_number", "schedule")
# Optional registry fields (v2.9): home address/landmark help staff reach the
# patient in a crisis. They are sensitive: masked for viewers, never exported
# in the plan CSV, and audit logs record only that records were viewed/changed.
TEXT_LIMITS = {"address": 160, "landmark": 100, "phone_number": 24, "schedule": 80}
# One city letter + digits: P11 (Punjab demo), D01 (Dadu). Codes only.
ID_PATTERN = re.compile(r"^[A-Z]\d{2,4}$")


class ValidationError(ValueError):
    """Carries a dict {field name: message} for the form."""

    def __init__(self, fields):
        self.fields = dict(fields)
        count = len(self.fields)
        super().__init__("Please fix %d field%s." % (count, "" if count == 1 else "s"))


def _one_of(raw, name, allowed, errors, label):
    value = raw.get(name)
    if not isinstance(value, str) or value not in allowed:
        errors[name] = f"{label} must be one of: {', '.join(allowed)}."
        return None
    return value


def validate_patient(raw, villages, taken_ids=(), editing=None):
    """Return a clean patient dict or raise ValidationError.

    raw        the untrusted dict (from JSON)
    villages   names a patient may live in
    taken_ids  IDs that already exist
    editing    the ID being edited (it may keep its own ID)
    """
    if not isinstance(raw, dict):
        raise ValidationError({"_": "Patient data must be a JSON object."})
    errors = {}
    for extra in sorted(set(raw) - set(PATIENT_FIELDS)):
        errors[extra] = "Unexpected field."

    pid = raw.get("id")
    if not isinstance(pid, str) or not ID_PATTERN.match(pid.strip().upper()):
        errors["id"] = ("ID must be one letter and 2 to 4 digits, like P11 or D01. "
                        "Use fictional IDs only, never real names.")
        pid = None
    else:
        pid = pid.strip().upper()
        if pid != editing and pid in taken_ids:
            errors["id"] = f"ID {pid} already exists."

    home = _one_of(raw, "home", villages, errors, "Home village")
    group = _one_of(raw, "group", config.GROUPS, errors, "Infection group")
    vehicle = _one_of(raw, "vehicle", config.VEHICLES, errors, "Vehicle")
    phone = _one_of(raw, "phone", ("yes", "no"), errors, "Phone")

    due = raw.get("due_day")
    # bool is a subclass of int in Python, so True/False must be rejected first
    if isinstance(due, bool) or due not in (0, 1) or not isinstance(due, int):
        errors["due_day"] = "Due day must be 0 (today) or 1 (tomorrow)."

    early = raw.get("early_ok")
    if not isinstance(early, bool):
        errors["early_ok"] = "Doctor approval for an earlier session must be true or false."

    text = {}
    for field, limit in TEXT_LIMITS.items():
        value = raw.get(field, "")
        if value is None:
            value = ""
        if not isinstance(value, str) or len(value.strip()) > limit:
            errors[field] = f"{field.replace('_', ' ').title()} must be text of at most {limit} characters."
            value = ""
        text[field] = value.strip()
    if text["phone_number"] and not re.fullmatch(r"[+0-9][0-9 ()-]{5,23}", text["phone_number"]):
        errors["phone_number"] = "Phone number may contain digits, spaces, +, - and brackets only."

    if errors:
        raise ValidationError(errors)
    return dict(id=pid, home=home, group=group, due_day=due,
                early_ok=early, vehicle=vehicle, phone=phone, **text)


def validate_patient_list(raw_list, villages):
    """Validate a whole saved list (also checks for duplicate IDs and the size limit)."""
    if not isinstance(raw_list, list):
        raise ValidationError({"_": "Patient list must be a JSON list."})
    if len(raw_list) > config.MAX_PATIENTS:
        raise ValidationError({"_": f"At most {config.MAX_PATIENTS} patients are allowed."})
    clean, seen = [], set()
    for raw in raw_list:
        patient = validate_patient(raw, villages, seen)
        seen.add(patient["id"])
        clean.append(patient)
    return clean
