"""The planner: runs the whole pipeline and manages staff approval.

Pipeline (every time the screen asks for the state)
  1. build the world: demo roads + saved patients + saved road reports
  2. knowledge: facts and rules
  3. route search: one road graph per vehicle type (travel times from the RF model)
  4. scheduler: safe options per patient, then the best non-clashing plan
  5. follow-up flag for each patient (SVC)

The program only ever SUGGESTS. A suggestion becomes "approved" only when
staff press Approve. Approved slots are then reserved: nobody else can take
them. On every replan each approval is checked again; if the roads, the
centre or the patient changed so that it is no longer safe, it is flagged
for review instead of being silently kept.
"""
import hashlib
import threading
import time

from . import config, geo, ml
from .export import plan_to_csv
from .knowledge import build_facts, report_problem
from .reports import apply_reports, merge_reports, road_keys_of, utc_now
from .spreadsheet import (SpreadsheetError, parse_registry_spreadsheet,
                          parse_spreadsheet)
from .template import (centre_template_csv, centre_template_xlsx,
                       patient_template_csv, patient_template_xlsx,
                       template_csv, template_xlsx)
from .scheduler import (build_domains, first_come, schedule, score, slot_key,
                        solve_csp, solve_ga)
from .search import build_graph, search
from .sync import sync_now
from .validation import ValidationError, validate_patient
from .verify import verify_plan
from .world import demo_world, road_key, slot_label


class NotFound(Exception):
    pass


class Conflict(Exception):
    """The screen was showing an out-of-date plan."""


class Planner:
    def __init__(self, storage, sync_url=None, now_fn=utc_now, ssl_context=None,
                 region=None, region_warnings=(), live=False):
        self.storage = storage
        self.region = region                # a World from region.py, or None = demo map
        self.region_warnings = list(region_warnings)
        self.live = live                    # live: real clock, no demo patients
        self.sync_url = sync_url
        self.now = now_fn
        self.ssl_context = ssl_context      # only tests pass one (self-signed cert)
        self.lock = threading.RLock()       # the server is multi-threaded

    # ------------------------------------------------------------ world ----
    def template(self):
        """A fresh copy of the map (the region file, or the fictional demo map)."""
        return self.region.copy() if self.region else demo_world()

    def plan_hour(self, now):
        """Hours since today 00:00 at which the plan is made.

        Demo: fixed at 06:00 so the demo always looks the same. Live: the real clock
        of this computer (its own time zone).
        """
        if not self.live:
            return config.PLAN_START_HOUR
        local = now.astimezone()
        return local.hour + local.minute / 60

    def build_world(self, now):
        world = self.template()
        world.patients = self.storage.load_patients()
        self._apply_centre_profiles(world)
        self._apply_centre_status(world)
        apply_reports(world, self.storage.load_reports(), now)
        return world

    def _apply_centre_profiles(self, world):
        """Staff-fed centre name/area/machines (form or Excel, v2.9)."""
        for cid, centre in world.centres.items():
            centre.setdefault("name", world.places.get(cid, {}).get("label", cid))
            centre.setdefault("area", centre["name"])
        for cid, prof in self.storage.load_centre_profiles().items():
            if cid not in world.centres:
                continue
            centre = world.centres[cid]
            if prof.get("name"):
                centre["name"] = prof["name"]
                world.places[cid]["label"] = prof["name"]
            if prof.get("area"):
                centre["area"] = prof["area"]
            centre["machines"] = dict(prof["machines"])

    def _apply_centre_status(self, world):
        """Staff-entered power / water / out-of-service machines."""
        for centre in world.centres.values():
            centre["all_machines"] = dict(centre["machines"])
            centre.setdefault("down", [])
        for cid, st in self.storage.load_centre_status().items():
            if cid not in world.centres:
                continue
            centre = world.centres[cid]
            centre["power"], centre["water"] = st["power"], st["water"]
            centre["down"] = [m for m in st["machines_down"]
                              if m in centre["all_machines"]]
            for mid in centre["down"]:
                centre["machines"].pop(mid, None)

    # ------------------------------------------------------------- plan ----
    def _compute(self, now):
        """Run the pipeline. Returns a dict with everything the screen needs."""
        models = ml.get_models(self.region.speeds if self.region else None)
        world = self.build_world(now)
        facts = build_facts(world)
        graphs = {v: build_graph(world, facts, v, models["regressor"]) for v in config.VEHICLES}
        plan_hour = self.plan_hour(now)
        domains, reasons = build_domains(world, facts, graphs, plan_hour)

        # 1. approvals that are still valid stay fixed and reserve their slot
        approvals = self.storage.load_approvals()
        fixed, invalid, taken = {}, {}, set()
        for p in world.patients:
            pid, ap = p["id"], approvals.get(p["id"])
            if not ap:
                continue
            wanted = (ap["centre"], ap["machine"], ap["start"])
            match = next((o for o in domains[pid]
                          if (o["centre"], o["machine"], o["start"]) == wanted), None)
            if match is None:
                invalid[pid] = "the approved slot is no longer safe or free (see the reasons below)"
            elif slot_key(match) in taken:
                invalid[pid] = "that machine slot was approved for another patient first"
            else:
                fixed[pid] = match
                taken.add(slot_key(match))

        # 2. everyone else is scheduled around the reserved slots
        rest = {pid: [o for o in opts if slot_key(o) not in taken]
                for pid, opts in domains.items() if pid not in fixed}
        suggested, method = schedule(rest)
        plan = dict(fixed, **suggested)

        rows = [self._row(world, facts, models, p, plan, fixed, invalid,
                          domains, reasons, approvals) for p in world.patients]
        return dict(world=world, facts=facts, graphs=graphs, domains=domains, plan_hour=plan_hour,
                    reasons=reasons, plan=plan, rows=rows, method=method,
                    approvals=approvals)

    def _row(self, world, facts, models, p, plan, fixed, invalid, domains, reasons, approvals):
        pid = p["id"]
        detail = self._follow_up_detail(world, facts, models, p)
        home_place = world.places.get(p["home"], {})
        row = dict(id=pid, home=p["home"], group=p["group"], vehicle=p["vehicle"],
                   phone=p["phone"], due_day=p["due_day"], early_ok=p["early_ok"],
                   home_label=home_place.get("label", p["home"]),
                   city=home_place.get("parent") or p["home"],
                   address=p.get("address", ""), landmark=p.get("landmark", ""),
                   phone_number=p.get("phone_number", ""),
                   schedule=p.get("schedule", ""),
                   call=detail["flag"], call_detail=detail)
        o = plan.get(pid)
        if o:
            row.update(
                status="approved" if pid in fixed else "suggested",
                centre=o["centre"], machine=o["machine"], start=o["start"],
                centre_name=world.centres[o["centre"]].get("name", o["centre"]),
                centre_area=world.centres[o["centre"]].get("area", ""),
                local_centre=bool(o.get("local")),
                referral=not bool(o.get("local")),
                day="Today" if o["start"] < 24 else "Tomorrow",
                clock=f"{o['start'] % 24:02d}:00", time=slot_label(o["start"]),
                route=o["route"], back=o["back"], minutes=round(o["minutes"], 1),
                out_minutes=round(o["out_minutes"], 1),
                back_minutes=round(o["back_minutes"], 1), why=[],
                approved_at=approvals.get(pid, {}).get("approved_at") if pid in fixed else None,
                evidence=self._evidence(world, p, o, reasons[pid]))
            return row
        why = []
        if pid in invalid:
            why.append(f"Earlier approval withdrawn: {invalid[pid]}.")
        if domains[pid]:
            why.append(f"All {len(domains[pid])} safe option(s) are used by other patients.")
        why += reasons[pid] or ([] if why else ["No allowed slot."])
        row.update(status="approval_invalid" if pid in invalid else "unplaced", why=why,
                   evidence=dict(objective=("Safety first: only trusted roads shallow enough for "
                                            "the vehicle; among safe options, most patients placed, "
                                            "then least travel. No safe option was found, so the "
                                            "planner refused instead of guessing."),
                                 rejected=list(reasons[pid])))
        return row

    def _evidence(self, world, p, option, rejected):
        """Why this route, in checkable facts: freshness of every road used,
        the objective that was optimised, and what was rejected and why."""
        roads = {road_key(r["a"], r["b"]): r for r in world.roads}
        used, ages = [], []
        for path in (option["route"], option["back"]):
            for a, b in zip(path, path[1:]):
                r = roads[road_key(a, b)]
                used.append(f"{a}-{b}")
                ages.append(r["hours_old"])
        return dict(
            objective=("Safety first: only trusted (fresh, open) roads shallow enough for "
                       f"a {p['vehicle']}, there and back; among safe options the planner "
                       "places the most patients, then prefers a centre in the patient's "
                       "own city, then least travel. "
                       + ("This centre is in the patient's own city."
                          if option.get("local") else
                          "REFERRAL outside the patient's city: no local centre had a "
                          "safe, suitable, free slot.")),
            roads_used=sorted(set(used)),
            oldest_report_hours=max(ages) if ages else None,
            report_age_limit_hours=config.MAX_REPORT_AGE_HOURS,
            rejected=list(rejected))

    def _follow_up_detail(self, world, facts, models, p):
        near_roads = [r for r in world.roads if p["home"] in (r["a"], r["b"])]
        risky = any(r["water_cm"] > 15 or report_problem(facts, road_key(r["a"], r["b"]))
                    for r in near_roads)
        nearest = min(world.straight_km(p["home"], c) for c in world.centres)
        return ml.predict_follow_up_detail(models["classifier"], models["labels"], dict(
            vehicle=p["vehicle"], road_risk="high" if risky else "low",
            phone=p["phone"], distance="far" if nearest > 8 else "near"))

    def _follow_up(self, world, facts, models, p):
        """SVC flag: should staff phone this patient? Never decides treatment."""
        near_roads = [r for r in world.roads if p["home"] in (r["a"], r["b"])]
        risky = any(r["water_cm"] > 15 or report_problem(facts, road_key(r["a"], r["b"]))
                    for r in near_roads)
        nearest = min(world.straight_km(p["home"], c) for c in world.centres)
        return ml.predict_follow_up(models["classifier"], models["labels"], dict(
            vehicle=p["vehicle"], road_risk="high" if risky else "low",
            phone=p["phone"], distance="far" if nearest > 8 else "near"))

    def plan(self, mask_private=False):
        """Everything the dashboard shows, as JSON-friendly data.

        mask_private (live viewer role): home address/landmark/phone number
        are replaced before leaving the server. Demo data is fictional and
        shown so the registry workflow can be demonstrated.
        """
        with self.lock:
            now = self.now()
            c = self._compute(now)
            rows, world = c["rows"], c["world"]
            if mask_private:
                rows = [dict(r, address="••• hidden for viewer" if r.get("address") else "",
                             landmark="•••" if r.get("landmark") else "",
                             phone_number="•••" if r.get("phone_number") else "")
                        for r in rows]
            count = lambda status: sum(r["status"] == status for r in rows)
            placed = count("approved") + count("suggested")
            meta = self.storage.load_meta()
            roads = [self._road_info(r, c["facts"]) for r in world.roads]
            state = dict(
                notice=config.LIVE_NOTICE if self.live else config.DATA_NOTICE,
                live=self.live, region_name=world.name,
                planning_time=(f"Today {int(c['plan_hour']):02d}:{int(c['plan_hour'] % 1 * 60):02d} (live clock)"
                               if self.live else
                               f"Today {config.PLAN_START_HOUR:02d}:00 (fixed demo scenario)"),
                slots=[slot_label(h) for h in (world.session_starts or config.SLOT_STARTS)],
                summary=dict(total=len(rows), placed=placed, approved=count("approved"),
                             suggested=count("suggested"),
                             unplaced=count("unplaced") + count("approval_invalid"),
                             roads_trusted=sum(r["trusted"] for r in roads),
                             roads_total=len(roads), method=c["method"]),
                places=[dict(name=n, **p) for n, p in world.places.items()],
                map=geo.map_block([dict(name=n, **p) for n, p in world.places.items()]),
                centres={cid: dict(power=v["power"], water=v["water"],
                                   machines=v["machines"], down=v.get("down", []),
                                   name=v.get("name", cid), area=v.get("area", ""),
                                   city=world.places.get(cid, {}).get("parent") or cid,
                                   all_machines=v.get("all_machines", v["machines"]))
                         for cid, v in world.centres.items()},
                roads=roads, patients=rows, plan_id=self._plan_id(rows),
                sync=dict(configured=bool(self.sync_url), host=self._sync_host(),
                          last=meta.get("last_sync")),
                saved_reports=len(self.storage.load_reports()),
                max_report_age=config.MAX_REPORT_AGE_HOURS,
                limits=dict(max_patients=config.MAX_PATIENTS,
                            water_cm=config.WATER_LIMIT_CM),
                timing=dict(pickup_lead_hours=config.PICKUP_LEAD_HOURS,
                            session_hours=config.SESSION_HOURS),
                villages=world.villages(),
                warnings=list(self.storage.warnings) + self.region_warnings,
                plan_hour=c["plan_hour"], now=now.isoformat())
            state["verification"] = verify_plan(state)
            trusted_ages = [r["hours_old"] for r in roads if r["trusted"]]
            state["credibility"] = dict(
                guarantee=("No planner can be 100% guaranteed. Credibility here means: "
                           "every suggestion shows its evidence, an independent checker "
                           "re-verifies it, uncertainty is labelled, stale or unsafe data "
                           "is refused rather than guessed, and staff approve every plan."),
                method=c["method"],
                deterministic=("Same data in, same plan out: fixed seeds, sorted options "
                               "and explicit tie-breaking."),
                objective=("Most patients placed safely first, then a centre in the "
                           "patient's own city, then least travel; referral outside "
                           "the city only if local is impossible. Unsafe options are "
                           "never in the domain."),
                verification=state["verification"],
                data_freshness=dict(
                    trusted_roads=sum(r["trusted"] for r in roads), total_roads=len(roads),
                    oldest_trusted_report_hours=max(trusted_ages) if trusted_ages else None,
                    report_age_limit_hours=config.MAX_REPORT_AGE_HOURS,
                    stale_or_unknown_refused=sum(1 for r in roads if not r["trusted"])),
                predictions=("Follow-up flag and travel times come from models trained on "
                             "SYNTHETIC data. They are advisory only, show their uncertainty, "
                             "and never override safety rules."))
            return state

    def _road_info(self, r, facts):
        problem = report_problem(facts, road_key(r["a"], r["b"]))
        closes = r["closes_at"]
        return dict(a=r["a"], b=r["b"], km=r["km"], water_cm=r["water_cm"],
                    status=r["status"], hours_old=r["hours_old"],
                    reported_at=r["reported_at"],
                    source=("report" if r["reported_at"] else
                            "no report yet" if self.live else "built-in demo data"),
                    trusted=problem is None, trust_note=problem or "trusted",
                    closes=slot_label(closes) if closes < 48 else None)

    @staticmethod
    def _plan_id(rows):
        """Fingerprint of who is placed where. Lets the screen prove it approved
        the same plan the staff member was looking at."""
        parts = sorted(f"{r['id']}:{r['centre']}:{r['machine']}:{r['start']}"
                       for r in rows if r["status"] in ("approved", "suggested"))
        return hashlib.sha1("|".join(parts).encode()).hexdigest()[:12]

    def _sync_host(self):
        from urllib.parse import urlsplit
        return urlsplit(self.sync_url).hostname if self.sync_url else None

    # --------------------------------------------------------- patients ----
    def add_patient(self, raw):
        with self.lock:
            patients = self.storage.load_patients()
            if len(patients) >= config.MAX_PATIENTS:
                raise ValidationError(
                    {"_": f"At most {config.MAX_PATIENTS} patients are allowed."})
            clean = validate_patient(raw, self.template().villages(),
                                     {p["id"] for p in patients})
            self.storage.save_patients(patients + [clean])
            return clean

    def update_patient(self, pid, raw):
        with self.lock:
            patients = self.storage.load_patients()
            index = next((i for i, p in enumerate(patients) if p["id"] == pid), None)
            if index is None:
                raise NotFound(f"There is no patient {pid}.")
            if isinstance(raw, dict) and raw.get("id", pid) != pid:
                raise ValidationError({"id": "The ID of an existing patient cannot be changed."})
            clean = validate_patient(dict(raw, id=pid), self.template().villages(),
                                     {p["id"] for p in patients}, editing=pid)
            patients[index] = clean
            self.storage.save_patients(patients)
            self._drop_approval(pid)        # changed details need a fresh approval
            return clean

    def patient(self, pid):
        """One saved patient (a copy), or None."""
        return next((dict(p) for p in self.storage.load_patients() if p["id"] == pid), None)

    def _effective_world(self):
        world = self.template()
        self._apply_centre_profiles(world)
        return world

    def set_centre_profile(self, cid, name, area, machines):
        """Feed centre data: name, area, machines/groups (v2.9)."""
        with self.lock:
            if cid not in self.template().centres:
                raise NotFound(f"There is no centre {cid}.")
            if not isinstance(name, str) or len(name.strip()) > 120:
                raise ValueError("Centre name must be text of at most 120 characters.")
            if not isinstance(area, str) or len(area.strip()) > 120:
                raise ValueError("Centre area must be text of at most 120 characters.")
            if (not isinstance(machines, dict) or not machines or len(machines) > 60
                    or not all(isinstance(m, str) and 1 <= len(m) <= 32
                               and g in config.GROUPS for m, g in machines.items())):
                raise ValueError("Machines must map machine codes to general, hbv or hcv.")
            profiles = self.storage.load_centre_profiles()
            profiles[cid] = dict(name=name.strip(), area=area.strip(),
                                 machines=dict(machines))
            self.storage.save_centre_profiles(profiles)
            return profiles[cid]

    def set_centre_status(self, cid, power, water, machines_down):
        """Staff report a power cut, no water, or machines out of service."""
        with self.lock:
            centres = self._effective_world().centres
            if cid not in centres:
                raise NotFound(f"There is no centre {cid}.")
            if not isinstance(power, bool) or not isinstance(water, bool):
                raise ValueError("power and water must be true or false.")
            if (not isinstance(machines_down, list) or len(machines_down) > len(centres[cid]["machines"])
                    or not all(isinstance(m, str) and m in centres[cid]["machines"] for m in machines_down)):
                raise ValueError(f"machines_down must be a list of machines of {cid}.")
            status = self.storage.load_centre_status()
            if power and water and not machines_down:
                status.pop(cid, None)          # back to normal: nothing to remember
            else:
                status[cid] = dict(power=power, water=water, machines_down=sorted(set(machines_down)))
            self.storage.save_centre_status(status)

    def delete_patient(self, pid):
        with self.lock:
            patients = self.storage.load_patients()
            if pid not in {p["id"] for p in patients}:
                raise NotFound(f"There is no patient {pid}.")
            self.storage.save_patients([p for p in patients if p["id"] != pid])
            self._drop_approval(pid)

    def _drop_approval(self, pid):
        approvals = self.storage.load_approvals()
        if approvals.pop(pid, None) is not None:
            self.storage.save_approvals(approvals)

    # ---------------------------------------------------- road reports ----
    def record_report(self, a, b, status, water_cm=None):
        """Staff type in a fresh report (timestamped now)."""
        with self.lock:
            now = self.now()
            raw = dict(a=a, b=b, status=status, reported_at=now.isoformat())
            if water_cm is not None:
                raw["water_cm"] = water_cm
            reports = self.storage.load_reports()
            merge_reports(reports, [raw], road_keys_of(self.template()), now)
            self.storage.save_reports(reports)

    def import_reports(self, feed):
        """Reports from a file (USB, message). Same checks as the online feed."""
        with self.lock:
            now = self.now()
            reports = self.storage.load_reports()
            changed = merge_reports(reports, feed, road_keys_of(self.template()), now)
            self.storage.save_reports(reports)
            return changed

    def import_file(self, filename, data):
        """Import an Excel/CSV/JSON road-report file. Returns (count, changed).

        Spreadsheet rows are converted to the same report format and go
        through the same all-or-nothing merge, newest-wins and 3-hour trust
        rules as JSON.  Nothing is saved if any row is wrong.
        """
        import json as _json
        name = (filename or "").lower()
        if name.endswith(".json"):
            try:
                parsed = _json.loads(data.decode("utf-8-sig"))
            except (UnicodeDecodeError, ValueError):
                raise SpreadsheetError(
                    "That file is not valid JSON, so nothing was imported.") from None
            feed = parsed.get("reports") if isinstance(parsed, dict) else parsed
            if not isinstance(feed, list):
                raise SpreadsheetError("That JSON file has no list of road reports.")
        else:
            feed = parse_spreadsheet(filename, data, self.template())
        changed = self.import_reports(feed)
        return len(feed), changed

    def road_template(self, kind):
        """The blank/example template for data gatherers, for THIS map."""
        world = self.template()
        return template_xlsx(world) if kind == "xlsx" else template_csv(world)

    def patient_template(self, kind):
        world = self._effective_world()
        world.patients = self.storage.load_patients()
        return patient_template_xlsx(world) if kind == "xlsx" \
            else patient_template_csv(world)

    def centre_template(self, kind):
        world = self._effective_world()
        return centre_template_xlsx(world) if kind == "xlsx" \
            else centre_template_csv(world)

    def import_patients_file(self, filename, data):
        """Excel/CSV patient registry import. All-or-nothing; returns count.

        Existing codes are updated (approval cleared), new codes added.
        Address/phone values are stored, never written to the audit log.
        """
        with self.lock:
            incoming = parse_registry_spreadsheet(
                filename, data, self.template(), "patients")
            patients = self.storage.load_patients()
            by_id = {p["id"]: p for p in patients}
            if len(set(by_id) | {p["id"] for p in incoming}) > config.MAX_PATIENTS:
                raise SpreadsheetError(
                    f"That would exceed {config.MAX_PATIENTS} patients; nothing imported.")
            clean = [validate_patient(p, self.template().villages(),
                                      set(), editing=p["id"]) for p in incoming]
            for p in clean:
                if p["id"] in by_id:
                    patients[patients.index(by_id[p["id"]])] = p
                    self._drop_approval(p["id"])
                else:
                    patients.append(p)
            self.storage.save_patients(patients)
            return len(clean)

    def import_centres_file(self, filename, data):
        """Excel/CSV centre data import. All-or-nothing; returns count."""
        with self.lock:
            profiles, status = parse_registry_spreadsheet(
                filename, data, self.template(), "centres")
            saved_profiles = self.storage.load_centre_profiles()
            saved_profiles.update(profiles)
            self.storage.save_centre_profiles(saved_profiles)
            saved_status = self.storage.load_centre_status()
            for cid, st in status.items():
                old = saved_status.get(cid, {})
                down = [m for m in old.get("machines_down", [])
                        if m in profiles[cid]["machines"]]
                if st["power"] and st["water"] and not down:
                    saved_status.pop(cid, None)
                else:
                    saved_status[cid] = dict(power=st["power"], water=st["water"],
                                             machines_down=down)
            self.storage.save_centre_status(saved_status)
            return len(profiles)

    def sync(self):
        with self.lock:
            return sync_now(self.sync_url, self.storage, self.template(),
                            self.ssl_context, self.now())

    # -------------------------------------------------------- approvals ----
    def approve(self, pid, centre, machine, start):
        """Approve ONE suggestion. The screen sends what the staff member saw."""
        with self.lock:
            now = self.now()
            row = next((r for r in self._compute(now)["rows"] if r["id"] == pid), None)
            if row is None:
                raise NotFound(f"There is no patient {pid}.")
            if row["status"] != "suggested" or \
                    (row["centre"], row["machine"], row["start"]) != (centre, machine, start):
                raise Conflict("The suggestion changed. Refresh and review it again.")
            self._save_approval(pid, row, now)

    def approve_all(self, plan_id):
        """Approve every current suggestion, if the plan is still the one on screen."""
        with self.lock:
            now = self.now()
            rows = self._compute(now)["rows"]
            if plan_id != self._plan_id(rows):
                raise Conflict("The plan changed. Refresh and review it again.")
            if not self.plan()["verification"]["ok"]:
                raise Conflict("The independent plan check found a problem. Nothing was approved; "
                               "review the plan and the warning on screen.")
            todo = [r for r in rows if r["status"] == "suggested"]
            for row in todo:
                self._save_approval(row["id"], row, now)
            return len(todo)

    def _save_approval(self, pid, row, now):
        approvals = self.storage.load_approvals()
        approvals[pid] = dict(centre=row["centre"], machine=row["machine"],
                              start=row["start"], approved_at=now.isoformat())
        self.storage.save_approvals(approvals)

    def unapprove(self, pid):
        with self.lock:
            self._drop_approval(pid)

    # ------------------------------------------------------------ misc ----
    def reset(self):
        with self.lock:
            self.storage.reset()

    def csv(self):
        return plan_to_csv(self.plan()["patients"])

    def compare(self, pid=None):
        """Method comparison for the 'AI methods' panel (all numbers are computed live)."""
        with self.lock:
            c = self._compute(self.now())
            models = ml.get_models(self.region.speeds if self.region else None)
            # --- routing: A* vs uniform cost vs greedy on one trip
            row = next((r for r in c["rows"] if r["id"] == pid), None)
            if row and row["status"] in ("approved", "suggested"):
                vehicle, start, goal = row["vehicle"], row["home"], row["centre"]
                depart = row["start"] - config.PICKUP_LEAD_HOURS
                label = f"{pid}: {start} to {goal} by {vehicle}, leaving {depart % 24:02d}:00"
            else:
                world = c["world"]
                start = next((n for n in sorted(world.places) if world.places[n]["kind"] == "village"), None)
                goal = next(iter(world.centres))
                vehicle, depart = "car", c["plan_hour"]
                label = (f"Example trip: {start} to {goal} by car, leaving "
                         f"{int(depart):02d}:{int(depart % 1 * 60):02d}")
            routing = []
            for mode, guaranteed in (("astar", True), ("ucs", True), ("greedy", False)):
                r = search(c["graphs"][vehicle], start, goal, depart, mode)
                routing.append(dict(method=mode, path=r.path,
                                    minutes=None if r.minutes is None else round(r.minutes, 1),
                                    expanded=r.expanded, guaranteed_cheapest=guaranteed))
            # --- scheduling: first-come vs backtracking vs genetic algorithm
            scheduling = []
            for name, run in (("first-come baseline", lambda: (first_come(c["domains"]), "")),
                              ("backtracking", lambda: self._csp_run(c["domains"])),
                              ("genetic algorithm", lambda: (solve_ga(c["domains"]), ""))):
                t0 = time.perf_counter()
                plan, note = run()
                seconds = time.perf_counter() - t0
                placed, _neg = score(plan)
                total = sum(o["minutes"] for o in plan.values())
                scheduling.append(dict(method=name, placed=placed, total_minutes=round(total, 1),
                                       seconds=round(seconds, 3), note=note))
            return dict(
                routing=dict(label=label, rows=routing),
                scheduling=dict(patients=len(c["rows"]), rows=scheduling,
                                note="Run on the current patient list, ignoring approvals."),
                models=dict(synthetic=True,
                            classifier=models["classifier_report"],
                            regressor=models["regressor_report"]))

    @staticmethod
    def _csp_run(domains):
        result = solve_csp(domains)
        note = f"{result.nodes} nodes, " + ("proven optimal" if result.optimal
                                            else "search limit reached")
        return result.plan, note
