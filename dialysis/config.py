"""Settings and safety limits in one place.

Every number here is a DEMO ASSUMPTION that real staff would have to confirm.
Nothing here is medical or safety advice.
"""

# ---- time model -------------------------------------------------------------
# Hours are counted from today 00:00, so 32 means tomorrow 08:00.
PLAN_START_HOUR = 6          # the plan is made at 06:00 today (fixed demo scenario)
SLOT_STARTS = (8, 13, 32, 37)  # today 08:00 / 13:00, tomorrow 08:00 / 13:00
SESSION_HOURS = 4            # length of one dialysis session
PICKUP_LEAD_HOURS = 2        # patient leaves home this long before the slot

# ---- road trust rules -------------------------------------------------------
MAX_REPORT_AGE_HOURS = 3     # a road report older than this is NOT trusted
MAX_FUTURE_SKEW_SECONDS = 300  # a report may be dated at most 5 min "in the future"
MAX_WATER_REPORT_CM = 500    # largest water depth a report may contain
MAX_SPEED_KMH = 60           # nothing travels faster; keeps the A* heuristic safe
RAIN_MM = 20                 # fixed rain value fed to the travel-time model

# ---- vehicles and infection groups -----------------------------------------
# deepest water (cm) each vehicle may cross (invented limits, not safety advice)
WATER_LIMIT_CM = {"rickshaw": 15, "car": 30, "tractor": 60}
VEHICLES = tuple(WATER_LIMIT_CM)
GROUPS = ("general", "hbv", "hcv")
ROAD_STATUSES = ("open", "blocked", "unknown")

# ---- limits that keep the prototype responsive ------------------------------
MAX_PATIENTS = 60            # exact search grows exponentially; keep input small
CSP_NODE_LIMIT = 200_000     # backtracking stops after this many search nodes
MAX_FEED_BYTES = 100_000     # largest online road-report feed we will read
SYNC_TIMEOUT_SECONDS = 8
MAX_REQUEST_BYTES = 64_000   # largest JSON body the local server accepts
MAX_IMPORT_REQUEST_BYTES = 2_900_000  # road-report file import (base64 of <=2 MB file)

# ---- local server -----------------------------------------------------------
HOST = "127.0.0.1"           # this computer only; never expose it to a network
PORT = 8000

DATA_NOTICE = ("FICTIONAL DATA. Student prototype, not a medical device, "
               "not clinically validated. Do not enter real patient data.")

LIVE_NOTICE = ("Decision support only. Not a medical device and not clinically validated. "
               "Staff must check every suggestion and approve it before anyone acts on it. "
               "Enter patient codes only, never names or phone numbers.")
