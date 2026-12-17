# Deploying in a clinic (one computer or the local network)

This is the intended setup: **one staff computer, or a small clinic network, offline-capable.**
Not for the public internet (see SECURITY.md).

## 1. Install
```
python -m venv .venv
.venv\Scripts\Activate.ps1          (Linux/macOS: source .venv/bin/activate)
pip install -r requirements.txt
python -m unittest discover -s tests -t .
```

## 2. Describe your region (no patient data in this file)
```
python manage_region.py template > region.json
```
Edit `region.json`: your villages, junctions, dialysis centres, roads, machines (group general / hbv / hcv), session start hours (`32` = 08:00 tomorrow), and **typical vehicle speeds** on your roads. Then check it:
```
python manage_region.py check region.json
```
Every road starts as *unknown* and is never used until someone reports it open (and the report is under 3 hours old).

## 3. Create accounts
```
python manage_users.py add admin1 admin
python manage_users.py add dr_khan doctor
python manage_users.py add coord1 coordinator
python manage_users.py add reception viewer
```
| Role | Can do |
|---|---|
| viewer | look, print, export |
| coordinator | + road reports, centre status, add/edit patients (not the doctor flag) |
| doctor | + approve plans, set the "doctor approved early session" flag |
| admin | + delete all data, read the audit log |

Use one account per person. Change passwords in the page ("Change password").

## 4. Start
This computer only:
```
python app.py --live --region region.json
```
Other computers on the clinic network (needs https because passwords travel over it):
```
python app.py --live --region region.json --host 0.0.0.0 --port 8443 --cert cert.pem --key key.pem --allowed-host dialysis-pc.clinic.lan
```
Staff open `https://dialysis-pc.clinic.lan:8443`. Get `cert.pem`/`key.pem` from your IT team (an internal certificate authority) so browsers trust it. Open the firewall for that port on the clinic network only.

Optional online road-report sync: `--sync-url https://your-feed.example/reports.json` (feed format in README). If the internet is down, the planner keeps working from saved data.

## 5. Day to day
* Set the computer's clock and time zone correctly: planning uses its clock.
* **Backups**: made at start-up and after changes (at most every 2 minutes) in `data/backups`. Copy that folder off the computer regularly. List/restore: `python backup_restore.py list|restore NAME` (stop the program first).
* **Audit log**: admin menu "Audit log", or `python manage_users.py audit`.
* **Paper fallback**: "Print plan" before a power or network failure; staff can follow the printed sheet.
* Keep the computer on a UPS if power cuts are likely.
* Turn on full-disk encryption (BitLocker) and lock the screen.

## 6. Docker (untested starting point)
```
docker build -t dialysislifeline .
docker run -p 8000:8000 -v dl-data:/data -v ./config:/config:ro -e TZ=Asia/Karachi dialysislifeline
```
Put `region.json`, `cert.pem`, `key.pem` in `./config`, create users first with `docker run --rm -it -v dl-data:/data --entrypoint python dialysislifeline manage_users.py --data-dir /data add admin1 admin`.
