# Premium Project

A local web app for the farmer premium projects, with **Solar Light** as the first project. It only
listens on `127.0.0.1`, so nothing leaves the laptop. It covers the whole project:

* **Installation report.** SW Maps exports are checked against the allocation (counts, pins, community,
  lamp numbers read from the photos, reused photos, tamper signs), reviewed lamp by lamp, approved and sealed.
* **First-year monitoring.** Monitoring survey exports are read into rounds (3, 6 and 12 months after
  installation by default): each lamp's state, hours of light, battery, damage and use, with photo checks
  against the installation photo, follow-up visits and a repairs board.
* **Proof.** Community proof packs for an auditor or customer to verify in the field (printable checklist,
  map, offline KML, photos, history and a seal), a sealed archive with an integrity check, and an audit trail.
* **More projects.** Each project has its own database files, SW Maps templates and field matching.

Emails are drafted in the premium mail design of the prepaid card app and opened in Outlook as unsent
drafts. Nothing is ever sent by the app.

## Run it

1. Install **Python 3.10+** (tick "Add Python to PATH" on Windows).
2. Optional but wanted: **Tesseract OCR**, so the lamp number is read from the photos. Install it from the app's **Settings → Engines** page (official installer link, a zip of a Tesseract-OCR folder, or a shared folder).
3. Double-click `start.bat` once. It puts a **Premium Project** icon on the desktop and in the Start menu, which opens the app from then on with no black window. The first run installs the packages (two are new in this version: reportlab for the PDFs and pyzipper for the locked archive).
4. The first start asks for the first **admin login**. Add the other users under **Settings → Users** (Admin, Reviewer, Viewer). Logins stay on this laptop. Forgot the admin password? Close the app and run `reset_password.bat`.
5. **Settings → Engines → Place list**: download the list of Nigerian places once for the community check.
6. Tried it out? **Settings → Before going live** wipes the test run after saving a backup zip; logins, projects, templates and settings stay.

To try it with made-up data first, double-click `start_demo.bat`: it runs a separate sample copy on
port 5058 with its own data folder, and writes six sample files into `demo_files` to upload in order.

Data (uploads, decisions, audit trail) lives in `%LOCALAPPDATA%\SolarLampVerification\data`; set `SOLAR_DATA`
to move it. Keep it off OneDrive. Data from the earlier Solar Lamp Verification app carries over.

## Working as a team

Settings, Team sharing connects each laptop to one shared OneDrive folder. Each laptop keeps its own database and works
offline; every minute it writes its own work into its own folder there and reads the others' (the later change wins).
Uploads, templates, reviews, flags, dates, answers, users, assignments and contacts are shared. Email drafts, proof
packs, check settings and a wipe are not. App updates go through the same folder, signed by the admin's laptop
(Ed25519), so only that laptop can push code to the others. Keep the folder private to the team.

## Acceptance

`ACCEPTANCE.md` is the tick list of every screen and action.

## Install dates and farmer names

The SW Maps installation template has no installation date or farmer name. Add them later:

* **Date installed:** on a lamp's profile, or upload an Excel with a lamp number column and a date column
  (on the Lamp profile page, or under SW Maps uploads as "Dates installed"). Until a date is set, rounds count from the SW Maps capture date.
* **Farmer names:** upload a farmer list (a lamp number column and a farmer name column) as a database file.

## Monitoring surveys

Monitoring needs its own SW Maps template. Add it under **Projects → Templates and fields** as a monitoring
template, check how each field is matched (lamp number, state, hours, battery, damage, use, photo), then upload
each round's export under SW Maps uploads with the round picked. `start_demo.bat` includes a sample template.

## What it checks

* **Template gate.** Only exports that match the approved SW Maps template (`solar/templates_swmt/`, now MALP Solar Light 23/24 v1.3) are accepted; anything else is listed as rejected with the reason and never counted.
* **Allocation.** Lamps are allocated per community. The target is the column "Lamps Allocated Based on Total Assigned Premium" (confirmed). Columns are found by their words, not their position.
* **Community.** The typed community is matched to an allocated one by exact name, old name or close spelling; unknown or blank communities and a farmer group that differs from the allocation are alerts. Each pin is compared with the community's other lamps (default 500 m), with the nearest other community, and, once the place list is loaded, with real villages near the pin.
* **Lamp numbers.** Blank, outside 1 to 322, used twice (with the distance between the two pins), and the number read from the photo against the typed one (match, mismatch, or unreadable, never guessed; the cut-out is shown).
* **Pins.** Missing, weak GPS (over 10 m), few satellites, no fix, two lamps on the same spot, captures too quick, impossible travel speed.
* **Photos.** Both template photos present; the same picture reused for another lamp or twice for one lamp; blurred or dark.
* **Progress.** Allocated, captured, clean, pending and extra per community and group; first and last capture; minutes in the field; who captured.

## Tamper checks: what metadata can and cannot prove

Metadata can show that a photo or a file is **inconsistent** with a live SW Maps capture. It can never prove
a photo is genuine, and a flag is not proof of fraud. Every result is a reason to ask the FC.

SW Maps' own camera saves photos **without camera details (no EXIF)**, resized to 1200 px. The app uses that:
each export has a house style (size, encoder settings, colour profile), and a photo that differs from it is flagged.

| Check | Catches | Strength |
|---|---|---|
| Photo differs from the export's house style, or carries full camera details | Photo from the phone camera app or the gallery, not SW Maps' camera | Medium (SW Maps also allows gallery photos) |
| Camera time vs the SW Maps time in the file name | Renamed or re-saved file | Strong when EXIF exists |
| Photo time vs the point's time (5 min before, 30 min after) | Old photo reused, or captured later than the pin | Medium (file names can be renamed) |
| EXIF GPS vs the pin | Taken elsewhere | Strong when present (most phones strip it) |
| Editing or sharing software tag, changed-after-taken | Edited or forwarded photo | Strong when present, easily stripped |
| Same file or same picture for another lamp | One pole photographed for several lamps | Strong |
| Zip entries saved at different times (data file vs the rest) | CSV or photo changed after SW Maps exported it | Strong |
| Data file vs FEATURE_POINTS (count, time, position) | Points edited, added or deleted in one file only | Strong |
| Time or number format changed, mixed line endings | File opened and saved in Excel or an editor | Medium to strong |
| Export written more than 2 days after the last capture | A longer window in which data could be changed | Context only |

**Cannot prove:** a photo with no flags is not proven genuine (EXIF is easy to strip or forge, and SW Maps strips it);
a gallery photo may be a real photo taken a minute earlier; phone clocks can be changed; a fake-GPS app gives clean
coordinates (only patterns like impossible speed expose it); edits made inside the SW Maps project before export leave
no trace in the export. **What closes the gap:** ask teams to share the SW Maps project file as well, keep the
untouched upload (it is fingerprinted with SHA-256 on arrival), and make one photo a close-up of the number plate.

## Sharing

An email draft (`.eml`, opens in Outlook as an unsent draft) has the summary table, the lamp map picture (one panel per
community) and the items to answer in the body, and attaches the Excel pack, a GeoJSON, a KMZ (opens in SW Maps and Google
Earth, with photos) and a stand-alone HTML map. The FC writes answers in column J of the sheet "Alerts to answer"; upload it back
under Group packs. Nothing is ever sent by the app.

## Tests

Every pull request runs the code check and all tests on GitHub (`.github/workflows/ci.yml`), with the real Flask.
Locally: `python -m pytest tests -q` runs on made-up data (`tools/make_demo.py`); no farmer data is stored in this repository.
