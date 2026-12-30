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

New here to check the code or the figures? Start with [docs/START-HERE-for-reviewers.md](docs/START-HERE-for-reviewers.md).

## Run it

1. Install **Python 3.10+** on each laptop (tick "Add Python to PATH" on Windows).
2. In the folder where you pull, double-click **Set up shared folder** (`Set up shared folder.bat`). It finds your team folder in OneDrive, or makes `OneDrive\Premium Project`, copies only the app's own files there and opens it. Then double-click **Premium Project** (`Premium Project.vbs`) in that OneDrive folder once. It makes the laptop's own copy of the app, checks that it opens, and puts a **Premium Project** icon on the desktop. The first start installs the packages and takes a few minutes; after that it also starts without internet.
3. The first start asks whether someone shared the folder with you. Choose **No, I am the first person and the admin** and make the login. That laptop becomes the admin's laptop.
4. **Settings → Team sharing → Start sharing**, then add people under **Users** and share the OneDrive folder with them (Can edit). They double-click **Premium Project** in it once: their laptop joins by itself and opens the sign-in page.
5. Optional but wanted: **Tesseract OCR**, so the lamp number is read from the photos (**Settings → Engines**), and the place list for the community check.
6. Tried it out? **Settings → Before going live** wipes the test run after saving a backup zip; logins, projects, templates and settings stay.

For a reviewer's own AI, double-click `make_review_pack.bat` after Publish to managers: it writes one zip in Documents with the code, the guide and the figures with made-up codes instead of names, lamp numbers and places. Anything in the figures that is not a code, a date, a count or one of the app's own words stops it, and it sends nothing.

Forgot the admin password? On the admin's laptop, close the app and run `reset_password.bat`. Keep a backup of the admin's laptop on a USB disk (**Backups**): it is the only place Admin exists, and putting that backup back on another computer makes that one the admin's laptop.

To try it with made-up data first, double-click `start_demo.bat`: it runs a separate sample copy on
port 5058 with its own data folder, and writes six sample files into `demo_files` to upload in order.

Data (uploads, decisions, audit trail) lives in `%LOCALAPPDATA%\SolarLampVerification\data`; set `SOLAR_DATA`
to move it. Keep it off OneDrive. Data from the earlier Solar Lamp Verification app carries over.

## Working as a team

One OneDrive folder holds the app and, beside it, `Premium Project team` with everyone's work. No laptop runs the app from
OneDrive: `launch.py` keeps a copy of its own on each laptop. At every start it takes whatever version is in the shared folder,
newer or older, checks that it opens first, and stays on the version it has when it doesn't, when a file is still on its way or
when the folder can't be found. To update everyone, pull and double-click **Set up shared folder** again (or replace the app's files there by hand); to go back, put the older ones
there. Only the app's own files are taken; anything else kept in the folder is left alone. Anyone who can edit the folder can change
the app, so share it with the team only.

Each laptop keeps its own database and works offline. Every 20 seconds it writes its own work into its own folder there (only when
something changed) and reads the others'; the later change wins. SW Maps files, reviews, monitoring answers, repairs, users,
questions, check limits and the published figures travel. Admin never does: access is given, and figures are published, on the
admin's laptop only. Email drafts, proof packs, the history, backups and a wipe stay on the laptop.

## Who sees what

| Role | Sees | Changes |
| --- | --- | --- |
| Admin | everything, live | everything; on the admin's laptop also access and publishing |
| Reviewer | the working pages, live | reviews, emails, monitoring |
| Viewer | the working pages, live | nothing |
| Super admin | every page, as last published | nothing |
| Manager | five report pages, as last published | nothing |

A person can hold several roles and uses one at a time (switch under the name in the side menu). **Settings → Publish to managers**
makes a fixed copy of the figures; managers and super admins see that copy until the next one. It has no passwords, keys, folder
paths or history, and phone numbers show as a code and the last 4 digits. Managers and super admins can Ask or flag from any page;
the admin answers in the **Issue box**.

The roles protect the screens, not the shared folder. Anyone who can open that folder can open the SW Maps files, with farmers' names
and phone numbers, and the team's work, with scrambled passwords. Share it only with people who may see those.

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
* **Pins.** Missing, weak GPS (over 10 m), few satellites, no fix, two lamps on the same spot, captures too quick, impossible travel speed. Weak GPS, satellites, fix, speed and the place list are off until switched on in Settings.
* **Photos.** Both template photos present; the same picture reused for another lamp or twice for one lamp; blurred or dark (off until the tamper check is switched on in Settings).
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
