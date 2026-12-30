# Start here: Premium Project, for a reviewer and their AI

Version 2.0. Written from the code of this version. A test (`tests/test_docs.py`) checks that every file, setting and
test named here exists.

## What the app is for

ofi gives solar lamps to cocoa farming communities as part of the farmer premium. This app checks that each allocated lamp was
really installed where it should be, and that it still works in its first year. Field assistants record each lamp in **SW Maps**, a
phone app. This app reads those files, checks them, lets a person decide, and keeps the proof.

It counts lamps, not money. It never sends anything: emails are drafts that a person sends from their own Outlook.

## Try it in five minutes

1. On Windows, run `start.bat` once, close it, then double-click `start_demo.bat`. It uses made-up data in a folder of its own.
2. Make the first login. Under Upload files, add files 1 and 2 from `demo_files`, then send file 2 to review at the upload check.
   Add file 3 under Projects, Templates and fields, as a monitoring template. Then upload files 4, 5 and 6.
3. Home, Review queue and Monitoring now show the sample. A few lamps have planted problems.
4. Settings, Users: add a person with the roles Manager and Super admin. Settings, Publish to managers: press the button.
5. Sign in as that person in a private window. Switch role under the name. Press any number, then Ask or flag.

To run the tests: `pip install -r requirements.txt pytest`, then `python -m pytest -q tests`. For the tests with old and new
versions side by side, put version 1.9 in a folder and name it in `OLD_APP`.

## Words

| Word | Meaning |
| --- | --- |
| Allocation | The workbook that says how many lamps each community should get |
| Capture | One lamp recorded in SW Maps: number, pin, photos, community |
| Lamp | One lamp number. Captured twice, it still counts once |
| Farmer group, community | A community belongs to one farmer group |
| Field assistant | The person who recorded the lamp. Nobody is assigned to particular lamps |
| Flag | Something a check found. A person confirms it or clears it |
| Round | One monitoring visit period: 3, 6 and 12 months after installation unless changed in Settings |
| Gone | Not in place any more: stolen, removed or missing |
| Missing | Not in place and nobody said why. The app never calls that stolen |
| To date | Everything until the figures were made, whatever month is chosen |

## The path of a lamp

1. **Upload.** The export must match the approved SW Maps template for at least 85% (`solar/ingest.py`, `ACCEPT_SCORE`).
2. **Upload check.** The file waits until a person sends it to review.
3. **Checks.** Each capture gets flags: High, Medium or Low (`solar/analysis.py`).
4. **Review.** A person confirms or clears each flag, then submits the lamp, or sends it back with a reason.
5. **Final approval.** The lamp is approved and sealed: photos, record and history with a fingerprint (`premium/packs.py`).
6. **Monitoring.** Survey exports add visits to a round. A bad state can open a repair: Open, Repair booked, Fixed, Closed.
7. **Publish to managers.** The admin makes a fixed copy of the figures. Managers see that copy until the next one.

## The rules, where they are, and the test that proves them

| Rule | Where | Test |
| --- | --- | --- |
| Lamps allocated come from the premium-based column of the workbook | `solar/allocation.py` | `test_allocation_picks_premium_column` |
| A total row is not a community, and a total that doesn't add up is said | `solar/allocation.py` | `test_total_rows_are_not_communities`, `test_a_total_that_does_not_add_up_is_said` |
| Rows left out or unreadable are named, never dropped in silence | `solar/allocation.py` | `test_rows_left_out_or_unreadable_are_said` |
| An export on another template is refused | `solar/ingest.py` | `test_nested_zip_wrong_template_and_names_do_not_matter` |
| Community: exact name, old name, or a close spelling (0.82, `name_match`); otherwise High | `solar/analysis.py` | `test_duplicate_lamp_far_pin_missing_photo_and_community` |
| Farmer group differs from the allocation: High | `solar/analysis.py` | `test_group_mismatch_and_weak_gps` |
| Same number twice: High when more than 25 m apart, else Medium | `solar/analysis.py` | `test_duplicate_lamp_far_pin_missing_photo_and_community` |
| Pin more than 500 m from the community's other lamps (`pin_far_m`): High | `solar/analysis.py` | `test_duplicate_lamp_far_pin_missing_photo_and_community` |
| Two lamps within 5 m of each other (`pin_same_m`), or a lamp that did not work at installation: High | `solar/analysis.py` | `test_two_lamps_on_one_spot_and_a_lamp_that_never_worked_are_flagged` |
| Same photo on two lamps | `solar/photos.py`, `solar/tamper.py` | `test_tamper_photo_with_camera_details_and_reused_photo` |
| Number read from the photo differs from the one typed (needs Tesseract) | `solar/ocr.py` | `test_lamp_page_says_why_no_number` (only that it says why it can't read) |
| Weak GPS, travel too fast, photo tamper signs, place list, no pole: off unless switched on in Settings | `premium/work.py`, `EXTRA_CHECKS` | `test_group_mismatch_and_weak_gps`, `test_no_pole_check_is_tuned_and_learns` |
| "Not stolen" is not stolen, "no damage" is not damaged | `premium/monitor.py` | `test_lamp_state_words`, `test_still_in_place_words` |
| Not in place with no reason is missing | `premium/monitor.py` | `test_not_in_place_with_no_reason_is_missing_and_old_visits_are_corrected_once` |
| A lamp counts once on every page, in one community | `premium/work.py`, `at_home`, `once` | `test_a_lamp_captured_twice_counts_once_on_the_other_pages_too`, `test_a_number_typed_in_two_communities_counts_in_one` |
| Lamps outside the allocation don't raise coverage | `premium/view.py` | `test_lamps_outside_the_allocation_do_not_raise_coverage` |
| The same survey file twice counts once | `premium/db.py`, `visit_key` | `test_visits_count_once_and_leave_with_their_file` |
| A lamp approved with an open flag, or without being submitted first, is refused unless the person says so again | `app.py`, `api_stage` | `test_final_approval_needs_the_flags_decided_and_the_lamp_submitted` |

Managers' figures (`premium/manager.py`):

| Number | What it counts | Its month |
| --- | --- | --- |
| Captured | lamp numbers with a capture, once each, plus captures with no usable number | first capture |
| Reviewed, Approved | lamps with a decision; lamps finally approved | last decision |
| Of allocated | captured lamps up to the community's allocation, never more | none |
| Errors | each different flag on a lamp sent to review | capture |
| Settled | the flag was cleared, or the lamp was approved | capture |
| Visited | lamps with a visit in the round, the latest visit of the round | visit |
| Repairs | repairs opened from monitoring | the visit that found it |

A record with no date counts "To date" only, and the page says how many. Tests: `test_every_number_opens_exactly_the_records_it_counts`,
`test_manager_totals_equal_the_working_pages`, `test_lamps_typed_in_two_communities_count_the_same_everywhere`,
`test_a_lamp_without_a_date_counts_to_date_only`.

## Who can do what

One person can hold several roles and uses one at a time. Only the role in use counts, and it is checked on every click
(`premium/users.py`, `sign_in_guard` in `app.py`).

| Role | Sees | Can change |
| --- | --- | --- |
| Admin | everything, live | everything. Gives access and publishes on the admin's laptop only |
| Reviewer | the working pages, live | reviews, approvals, emails, monitoring, repairs |
| Viewer | the working pages, live | nothing |
| Super admin | every page, as last published | own questions, own password, role in use |
| Manager | five report pages and My questions, as last published | own questions, own password, role in use |

- Every change by a super admin or manager is refused by the server by default. The short list of exceptions is `VIEW_POST` in
  `app.py`. Tests: `test_super_admin_opens_every_page_and_changes_nothing`, `test_manager_opens_only_the_report_pages`.
- A missing or unknown role opens nothing: `test_a_blank_or_unknown_role_opens_nothing`.
- A role taken away, or a login switched off, stops the next click: `test_a_role_taken_away_or_a_login_switched_off_stops_the_next_click`.
  On another laptop that happens once OneDrive has brought the change.
- There is always one active admin: `test_the_only_admin_stays_and_unknown_roles_are_refused`.
- Passwords are kept only as PBKDF2-SHA256 hashes with 260,000 rounds. A sign-in ends after 12 hours without use.

## Publish to managers

`premium/publish.py` makes one fixed, read-only copy with its date, time and who made it. It leaves out password hashes, sign-ins,
keys, folder paths, the history and email drafts. Phone numbers, and other numbers of 10 to 16 digits typed in a remark, become a code and the last
4 digits. A number written in words or in an unusual way can still slip through. Names stay, which the owner chose. Tests: `test_the_copy_holds_nothing_private`, `test_a_phone_number_typed_in_a_remark_is_never_published`,
`test_figures_stay_until_the_next_publish_and_match_right_after`.

## Starting and sharing

One OneDrive folder holds the app and, inside it, the `Premium Project team` folder.

- **Starting** (`launch.py`): each laptop makes its own copy of the app and runs that one. At each start it takes whatever version is
  in the folder, newer or older, once that version loads. Otherwise it stays on the one it has. Tests: `tests/test_launch.py`.
- **Putting it there** (`Set up shared folder.bat`, `tools/share_folder.py`): the owner double-clicks it where they pull. It copies only the files listed in
  `FILES.json`, asks before it copies, and refuses half a pull. Tests: `tests/test_share_folder.py`.
- **Joining**: a new laptop joins by itself and shows the sign-in page. With no team in the folder yet, it asks which of the two it is.
- **Sharing** (`premium/team.py`): each laptop writes only in its own subfolder, every 20 seconds. The later change wins. When two
  laptops changed the same thing within half an hour, a person chooses on Team sharing. Tests: `tests/test_team.py`.
- **Admin never travels.** Access is taken from the admin's laptop only. The admin's laptop can take Admin away, or switch a login off, everywhere.
- **Not shared:** history, backups, email drafts, proof packs and a wipe.

**What a person with access to the folder could do.** They can change the app that every laptop runs, open the SW Maps files with
farmers' names and phone numbers, and copy the scrambled passwords. The owner knows this and shares the folder with the team only.
The roles above protect the screens, not that folder. Hosting is the answer to this, later.

## Files

| File | What it holds |
| --- | --- |
| `app.py` | every page and action, and the sign-in check in front of them |
| `solar/` | reading files and the checks. `store.py` holds the database, settings and history |
| `premium/work.py`, `premium/view.py` | what the working pages count and show |
| `premium/monitor.py`, `premium/field.py` | monitoring visits, repairs, reports for the field |
| `premium/manager.py`, `premium/publish.py`, `premium/issues.py` | managers' pages, the fixed copy, questions |
| `premium/users.py`, `premium/team.py`, `launch.py` | logins and roles, sharing, starting and updating |
| `premium/packs.py`, `premium/golive.py`, `premium/backups.py` | seals and proof packs, the wipe before going live, backups |
| `tools/` | sample files, the layout check in a browser, the file list, the review pack (`tools/review_pack.py`, `test_the_review_pack_has_codes_and_the_same_totals`) |

The database is one SQLite file on each laptop, in `%LOCALAPPDATA%\SolarLampVerification\data`. The history is chained: each line holds the
fingerprint of the one before, so a changed line shows (`test_audit_chain_detects_edit`).

## Older decisions that were replaced

- Up to 1.9, anyone with Admin was admin on every laptop. Now only on the admin's laptop, after a one-time choice of who stays admin.
- Up to 1.9, updates were signed and installed from Settings. Now the laptop takes the version in the shared folder.
- Up to 1.9, a lamp not in place was called stolen when no reason was given. Now it is missing.
- Version 1.9 took out the checks that compared lamps with an assigned field assistant, because nobody is assigned to lamps.

## What the app cannot do

- Prove that a photo is real. Metadata can show that something doesn't fit, never that it is genuine.
- Read every lamp number. Without Tesseract it reads none, and says so.
- Reach a laptop still on 1.9 with everything: undone decisions, and an admin login switched on again, arrive there only after its update.
- Merge two different edits of one record. One of them is kept.
- Stop someone with the shared folder from changing the app.
- Work for many people at once from one place. It is made for a few laptops, each on `127.0.0.1` only.

## Not tested yet

- Real OneDrive syncing between real laptops, and the double-click start on a real Windows laptop.
- The layout of the new 2.0 screens in a real browser. The check exists (`tools/ui_check.py`) and runs on GitHub, not yet for 2.0.
- Reading numbers from photos, and an allocation workbook in .xlsb format.
- The app's totals against the real source files, counted without the app.

## Good questions for a review

1. Is one approval enough? A reviewer can submit a lamp and also give the final approval.
2. Are the limits right: 500 m from the community's other lamps, 5 m between two lamps, 85% template match?
3. Should weak GPS and photo tamper signs be on? They are off unless switched on.
4. A lamp captured twice in two communities counts where it was approved, else where it was captured first. Is that right?
5. Is it right that a repair counts in the month of the visit, not the month it was reported?
6. Who may open the shared folder, and who checks that list?
7. When should the app move to a company server with company sign-in?
