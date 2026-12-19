# Solar Lamp Verification

A local web app (it only listens on `127.0.0.1`) that checks SW Maps solar lamp captures against the
allocation: how many lamps were allocated, captured and are still pending, whether each pin, community,
photo and lamp number holds up, and whether any photo or export shows signs of tampering. It builds one
pack per farmer group, so that group's field coordinator (FC) answers every item for their group.

Built on the design of the SW Map Review app (Prepaid-Card-Automation): the same look, local-only data,
Tesseract OCR, duplicate-photo fingerprints, a tamper-evident audit trail and unsent Outlook drafts.

## Run it

1. Install **Python 3.10+** (tick "Add Python to PATH" on Windows).
2. Optional but wanted: install **Tesseract OCR** (<https://github.com/UB-Mannheim/tesseract/wiki>, or `apt install tesseract-ocr`) so the lamp number is read from the photos.
3. Double-click `start.bat` (Windows) or run `./start.sh`. The first run installs the packages.
4. **Settings → Place list**: download the GeoNames list of Nigerian places once (about 3 MB) for the community check.

Data (uploads, decisions, audit trail) lives in `%LOCALAPPDATA%\SolarLampVerification\data`
(`~/.local/share/SolarLampVerification/data` elsewhere); set `SOLAR_DATA` to move it. Keep it off OneDrive.

## Use it

| Step | Where |
|---|---|
| Upload the allocation workbook (`.xlsb`, `.xlsx` or `.csv`) | Progress |
| Upload SW Maps exports: a zip, a zip of zips, a KMZ, or a CSV with its Media folder. File names do not matter | Progress |
| See allocated / captured / pending by group and community, capture dates and time in the field | Progress |
| Every lamp as a pin, coloured by status; click for photos and alerts | Lamp map |
| Review each alert, record the FC's answer, approve or return it | Alerts |
| Excel pack, GeoJSON, KMZ, stand-alone HTML map and an unsent email draft per farmer group | Group packs |
| Read the FC's filled workbook back in | Group packs → Get the answers back |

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

`python -m pytest tests -q` runs on synthetic data; no farmer data is stored in this repository.
