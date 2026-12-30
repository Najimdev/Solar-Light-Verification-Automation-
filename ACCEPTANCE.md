# Premium Project: acceptance tick list

Tick each line when it works on your laptop. Lines marked **(sample)** are easiest to check with the
sample files: double-click `start_demo.bat`, then upload the files in `demo_files` in the order of
their numbers. Your real data stays in its own folder and is never touched by the sample app.

Anything loading shows the prepaid card app's cue: a thin moving bar at the top, and a spinner on the
button you pressed.

## Starting

- [ ] The first start asks you to create the first admin login (your name, a username and a password); after that the app asks everyone to sign in
- [ ] The sign-in page, menu, browser tab and desktop icon keep the PR #4 look: the ofi logo on a white tile, ofi purple, and the same desktop icon as before

- [ ] `start.bat` makes this laptop's own copy of the app and opens it in the browser at `http://127.0.0.1:5057/` (the first run installs the packages)
- [ ] After `start.bat` has run once (or after double-clicking `Premium Project.vbs`), a **Premium Project** icon is on the desktop and in the Start menu; it opens the app with no black window, or just opens the browser when the app is already running
- [ ] `start_demo.bat` opens a separate sample copy at `http://127.0.0.1:5058/` and writes the sample files into `demo_files`
- [ ] The app is called **Premium Project**, and **Solar Light** opens first
- [ ] The side menu works like the Prepaid Card app's: a slim bar of icons that opens while the mouse is over it, and the pin at its top keeps it open (each laptop remembers)
- [ ] Menu groups follow the work: Home, Installation, Lamps, Monitoring, Proof and reports, then Projects, Settings and Help; the group you are in is highlighted
- [ ] Each group's pages show as tabs at the top of the page (Installation has 7: Allocation, Upload exports, Upload check, Send back, Review, Justifications, Final approval)
- [ ] On a phone the menu slides in from the button at the top, and tables show each row as a small card
- [ ] Starting the app (icon or start.bat) while an older copy is still running closes the older copy, so you always see the newest version
- [ ] No page shows code by mistake, like "built-in method" or "None"
- [ ] Cards, buttons, filters and tables line up on one grid; nothing on a page scrolls inside a box (only the page itself scrolls)
- [ ] On a lamp page, Submit and open next sits in a bar at the bottom of the screen
- [ ] Ctrl+K (or the search box) finds a page or a lamp by number, community or field assistant
- [ ] "What's new" tour walks through the 8 new features (zoomable number cut-out, side-by-side photos, photo timeline, pins for lamps not captured, route replay, lamps per day, a switch for every check with the no-pole check, sealed proof archive)
- [ ] There is no "All screens" tab any more
- [ ] "How the app works" shows the architecture picture

## Solar Light: dashboard

- [ ] Allocated, captured, flagged, to check, approved and coverage figures match the data **(sample: 32 allocated, 33 captured)**
- [ ] Clicking Flagged or To check opens the review queue already filtered
- [ ] Lamps captured per day chart; pointing at a bar shows the day and count
- [ ] Farmer group table; clicking a group opens the queue filtered to it
- [ ] Mini map with pins; the bell lists what needs you

## SW Maps uploads

- [ ] Drop or choose a file (zip, zip of zips, KMZ, CSV, XLSX, XLSB); the app works out what it is, or you pick
- [ ] A new installation export is **held at the upload check** and does not reach the review queue yet
- [ ] Upload check: one card per file, with what to fix, what to look at, the file name check (GROUP_Community_FA_date), and the buttons to send it to the review queue or set it aside
- [ ] "Send to the review queue" releases it; the lamps then show in the queue
- [ ] Set aside / restore an upload
- [ ] A monitoring export with its round picked is read straight into the round **(sample: file 4 gives 14 visits)**
- [ ] Send back for correction: lines grouped per export; add or remove a line; "Make the email" drafts it in the premium mail design
- [ ] Allocation page lists communities, groups and lamps allocated **(sample: 3 communities)**

## Review

- [ ] Review queue: risk, lamp, group and community, field assistant, stage, auto check, top issue
- [ ] Filters: search, stage, result, field assistant, issue type, group; sort by priority, number, newest, surest good or surest problems
- [ ] Project switch on the list (All projects / each project); the choice carries to every list
- [ ] Picking an issue type shows "Same answer for all", to confirm or clear that issue on every listed lamp at once
- [ ] Final approval tab lists only submitted lamps
- [ ] Clicking a lamp opens its page with its real photos, number cut-out, pin, community, photo timeline, history and every flag
- [ ] Confirm, clear or undo each flag; the counter and the section tiles update
- [ ] Submit is blocked while a flag is open; "Next open flag" jumps to it
- [ ] Submit and open the next lamp; final approve; send back (justification or recapture) with the lines pre-filled; save draft; undo submit
- [ ] Keys: J next lamp, K previous lamp, Ctrl+Enter submit
- [ ] Final approval seals the lamp in the proof archive
- [ ] Number correction (when the reader and the typed number differ) is kept without changing the SW Maps file
- [ ] Justifications: to email (one email per farmer group), waiting (add the answer they gave), responded (approve, return or ask for a recapture), delays by email with Remind
- [ ] "Read answers back" takes the group's filled Excel and records the answers

## Lamp map

- [ ] Every lamp is a pin coloured by its check; pan, zoom, fit; group pins by community
- [ ] Filter by result and by farmer group; "Go to lamp number"
- [ ] Clicking a pin shows its photos, details, history by round and an open issue, with Open the lamp, Zoom here and Profile
- [ ] Colour by round: pins show each lamp's state at 3, 6 or 12 months
- [ ] Faint pins for lamps allocated but not captured
- [ ] Route replay: pick a field assistant and day; steps play with distance and time; odd jumps are marked

## Project monitoring

- [ ] Project overview: installed, visited, working rate, state by round, use, hours of light, communities with state / LGA / group filters; clicking a community opens it on the map
- [ ] Monitoring rounds: tabs for installation and each round (3, 6, 12 months by default); counts; filter by state; clicking a lamp opens its survey **(sample: 3 months shows 14 visited, 10 working, 1 stolen)**
- [ ] Survey page: the answers (still in place, state, hours, battery, damage, use) can be changed; photo checks against the installation photo (same file, near-identical picture, distance from the installation pin, blur, darkness, bright spot); Read again; Accept; Raise a repair
- [ ] Follow-up visits: per community, who to visit, planned date (saved when changed), "Draft follow-up email"
- [ ] Monitoring issues board: Open, Repair booked, Fixed, Closed; a lamp found faulty, damaged, dim, removed or stolen opens an issue by itself; Move to the next stage
- [ ] Reports: installation report, each round, year-one summary; preview; Excel and PDF download

## Reports and proof

- [ ] Group packs: Excel pack per farmer group; email draft; read answers back
- [ ] Emails: every draft the app made, in the premium mail design; preview; set To and Cc; "Draft in Outlook" opens it as an unsent draft (nothing is sent until you press Send in Outlook); .eml download
- [ ] Community proof packs: pick a community; pack for auditor, customer or field team; choose what goes in (printable checklist PDF, map, offline KML, photos, history, seal); preview the checklist; download
- [ ] Proof archive: Seal approved lamps; Check integrity shows a tick per sealed lamp; view a seal; password-locked archive download
- [ ] Audit trail: every action with who and when; the chain check; Excel export

## Lamp profile

- [ ] Find a lamp by pole number, farmer or community
- [ ] Farmer name shows once a farmer list is uploaded **(sample: file 6)**
- [ ] Date installed: set it on the profile, or upload dates for many lamps **(sample: file 5)**; age and next round count from it
- [ ] Condition in order, photos by round, use, issues, proof pack button, show on map, previous / next lamp

## Projects

- [ ] All projects page; each project has its own page under Projects
- [ ] Add project: name, item name, area, start date, monitoring rounds, database files, SW Maps templates; it appears in the menu and the project switch
- [ ] Templates and fields: each template's fields matched to what the app uses; the checks that a match turns on or off; Save the mapping
- [ ] More database files and templates can be added to a project

## Settings

Settings now has 4 tabs: Settings, Users, Engines and Before going live.

- [ ] Your login: your name and role, Change my password and Sign out (your name goes on decisions, the audit trail and email sign-offs)
- [ ] A switch for every check; the count of checks on; the no-pole check list
- [ ] Rounds (months after install), round window, number reader confidence
- [ ] Place list download for the community check

## Users and sign-in

- [ ] Users (admin): add a user with a name, username, role (Admin, Reviewer, Viewer) and first password
- [ ] The new user signs in and has to choose their own password before anything else
- [ ] A Viewer can open every page but every change says "Your login can look but not change anything"
- [ ] A Reviewer can review, flag, send back and email, but not change settings, users, engines or wipe
- [ ] Change a user's role, set a new password, switch a login off (they are signed out at once); you can't switch off yourself or remove the only admin
- [ ] Sign out (menu footer or Settings); a sign-in ends after 12 hours without use
- [ ] Forgot the admin password: close the app and double-click `reset_password.bat`

## Engines

- [ ] Engines shows whether Tesseract (the number reader) is ready, its version and languages, or "Not installed"
- [ ] Install it from the official installer link, then Re-check finds it
- [ ] Or upload a zip of a Tesseract-OCR folder, or copy it from a folder (for example a shared OneDrive folder): the app keeps its own copy, no admin rights needed
- [ ] Photo checks show as built in; Python packages show installed or missing

## Lamp number

- [ ] Each lamp page shows "Number read from the photo" with the number large, and whether it matches what was typed
- [ ] When no number shows, it says why: Tesseract not installed (with a link to Engines), reader switched off, no photo, or not readable in the photos

## Before going live (admin)

- [ ] The page lists what the wipe removes (counts) and what it keeps
- [ ] The button works only after you type WIPE
- [ ] Back up, then wipe: a backup zip downloads (also kept in the data folder's `backups`), then uploads, reviews, flags, emails, monitoring, seals and packs are gone; logins, projects, templates, settings and the audit trail stay
- [ ] "Keep the database files" keeps the allocation list, farmer list and dates installed
- [ ] The audit trail shows the wipe, and its check still passes

## Team sharing (OneDrive)

- [ ] Settings, Team sharing, Start sharing (admin): the folder that holds the app; the app makes "Premium Project team" in it
- [ ] Add a person on Users, share that folder with them (Can edit); they double-click Premium Project in it once and get the sign-in page
- [ ] Both laptops show in the list, with who is signed in and Online or Offline
- [ ] An upload, a review or a flag decision on one laptop arrives on the other within a minute or two of OneDrive syncing (or press Share now on both)
- [ ] When both change the same lamp, the later change wins; a user added on the admin's laptop can sign in on the other
- [ ] Email drafts, proof packs, the history and a wipe stay on the laptop that made them; the check settings come from the admin's laptop

## Backups

- [ ] Back up now downloads a zip and lists it; Download works from the list
- [ ] Pick a backup folder (a USB disk or your own OneDrive); the team folder and the data folder are refused
- [ ] Automatic backup: one a day after the hour you pick, the newest 7 kept
- [ ] Restore (type RESTORE): a safety copy is made, then close and reopen the app; the backup's work is back and the laptop keeps its team link

## Repeat mistakes, learning, workload

- [ ] Proof and reports, Repeat mistakes: a grid of field assistants against mistake types (darker red for a higher share, outlined when repeated), a trend arrow and a status (Retrain now, Coach, Watch, On track)
- [ ] A card per field assistant with repeat mistakes: the 6-week trend, what to retrain, a colleague to visit, links to the lamps
- [ ] "Only what reviewers confirmed" and "Repeated after" change the counts; Download Excel has 4 sheets; Email the coordinators drafts one email per farmer group with the workbook
- [ ] Learning: each check's confirmed and cleared counts and its weight in the risk score; checks confirmed 95% of the time over 30 decisions are sure problems
- [ ] Review queue, "Only sure problems", and Learning, "Send ... for justification": sends them together and keeps one in twenty back for you to open
- [ ] Installation, Workload: assign a reviewer to each farmer group; Even out the work gives unassigned groups to whoever has least; the queue's "Only my groups" shows yours

## Status export, contacts and emails

- [ ] Reports, Daily status export: Excel (lamp status and a summary by status, group and field assistant), CSV and JSON; the admin can rename the statuses
- [ ] Contacts: add a field coordinator, program coordinator or manager with the farmer groups they cover, or load many from the Excel template
- [ ] A new group email has To filled with that group's field coordinators and Cc with its program coordinators and managers
- [ ] Each new email opens in Outlook straight away as an unsent draft (switch in Settings, Emails)

## Wrong field assistant and inactive lamps

- [ ] On a lamp page, "Wrong field assistant or not a real lamp?": reassign the field assistant (counts and mistakes move to them) or mark the lamp inactive with a reason
- [ ] An inactive lamp leaves every list and count, shows under SW Maps uploads, Inactive lamps, and "Make active again" brings it back

## Troubleshooting and app updates

- [ ] Settings, Troubleshooting shows the version, folders, sizes, Tesseract, team folder, the audit check and the last errors
- [ ] Download details for support gives a text file with no farmer data; Check the database says whether it is whole
- [ ] App updates: put the new files in the shared folder; at its next start each laptop takes them once they are complete and load, else it stays on the version it has

## Speed and reliability (1.5)

- [ ] Every pull request shows a "Checks" result on GitHub (code check and all tests with the real Flask); a red one means don't merge yet
- [ ] Close the app and open it again: lamp pages show their read numbers at once, without reading every photo again
- [ ] Confirming or clearing a flag, or a review decision, saves at once without the "checking" wait (the checks only run again after an upload, a setting or a template change)
- [ ] A large SW Maps zip uploads without the laptop slowing down (photos are read from the zip only when needed)
- [ ] Settings, Users, Engines, Team sharing, Backups, Troubleshooting, Workload, Repeat mistakes, Learning and Contacts load when you open them, so Home opens faster
- [ ] Each morning the self-check runs; if the database, audit trail, newest backup, disk space or team folder has a problem, Home shows a warning with "Check again"
- [ ] Each backup shows "Checked" in the list (opened again and its database checked); a wipe stops if its backup fails the check
- [ ] Team sharing: when two laptops change the same lamp within half an hour, "Changed on two laptops at once" lists both; Keep mine or Keep theirs settles it on every laptop
- [ ] Troubleshooting lists the daily log files (every upload, decision, share, backup and error); the admin can download them
- [ ] Pull the plug while the app is saving (or end it in Task Manager): it opens again with the last saved work and the database check passes

## Field features (1.6)

- [ ] No-pole check (R17): on your real photos it flags fewer lamps that do have a pole (a number plate or branch across the pole, or a slight lean, no longer trips it); Settings shows its pole line
- [ ] After 5 or more reviewers' answers on no-pole flags (Clear when there is a pole, Confirm when there isn't), Settings says the line is learned from them, and similar photos follow their answers
- [ ] Reports, Monthly funder report: pick a month, Download the PDF: one page with lamps captured, approved and installed, visits, share working, repairs and farmer quotes; anything your template doesn't collect is named at the bottom
- [ ] Monitoring, Follow-up visits, "Messages for field assistants this week": one message per field assistant for visits due in 7 days or late; WhatsApp and Text open with the message ready (phone from Contacts, role Field assistant); Copy works
- [ ] Monitoring, Farmer feedback: per community, what lamps are used for, themes from what farmers said and a few quotes; Download Excel lists every answer
- [ ] Monitoring, Repairs, Warranty claims: set the supplier, their email and the warranty months; open repairs on dim, faulty or damaged lamps within warranty are listed (removed, stolen, no date installed and out of warranty are left out and counted)
- [ ] Make the claim: a zip with the claim sheet and each lamp's installation and latest photo downloads, and an email to the supplier is drafted with the sheet

## Uploads, people and speed (1.7)

- [ ] Upload files: choose files and press Upload. A panel opens first with each file's kind, size and a green, amber or red mark: uploaded before, template match, lamps, new lamp numbers, numbers already in the app, numbers used twice, rows with no number, lamps missing a photo, communities not on the allocation sheet
- [ ] Cancel in that panel saves nothing (the uploads list and counts stay the same); Import saves the files as before and opens the upload check
- [ ] The small "Upload dates installed" button on Lamp profiles still uploads straight away, with no panel
- [ ] Proof and reports, Scorecards: one row per enumerator with lamps, sent back and the share, the last 6 weeks (captured and share sent back), top mistakes and status; Repeat mistakes is one click away
- [ ] Messages for enumerators: WhatsApp and Text open with the scorecard message ready (phone from Contacts with the same name); Copy works
- [ ] Installation, Trainers and groups: Farmer groups shows communities, target, captured, approved, a progress bar, in review, sent back, must fix, have a look and trainers; Trainers shows trainer ID, groups, communities, counts, progress and last capture
- [ ] Lamp map popup and the lamp timeline open faster: they show small saved copies of photos; clicking one still zooms to the full photo
- [ ] Before going live, Wipe also removes the saved small photo copies

## Roles, publishing, questions and one shared folder (2.0)

- [ ] In the folder where you pull, double-click Set up shared folder: the app's own files, and nothing else, are in one OneDrive folder, which opens; after the next pull it updates the same folder
- [ ] Put the app in one OneDrive folder and double-click Premium Project in it: the app opens, and the desktop icon opens it from then on
- [ ] Users: tick several roles for one person; under their name in the side menu they switch between them, with no new sign-in
- [ ] After the update from 1.9 in a team: Users asks once who stays admin; nobody loses anything until you press Save
- [ ] Take a role away or switch a login off: that person is signed out on their next click (on another laptop, after it has shared)
- [ ] Settings, Publish to managers: the table shows each copy; a manager's figures stay the same until you publish again
- [ ] Sign in as Super admin: every page opens with its buttons; pressing any of them says "View only. Nothing was changed."
- [ ] Sign in as Manager: Dashboard, Installation, Errors, Monitoring, Repairs and My questions, and nothing else
- [ ] Press any number on a manager page: the lamps it counts show below, with the same total, and in the Excel
- [ ] Ask or flag on any manager page: it shows in the Issue box with the page, filters, number and record; your answer shows on My questions
- [ ] A new laptop: double-click Premium Project in the shared folder; it joins by itself and opens the sign-in page
- [ ] Put a newer version in the shared folder: each laptop takes it at its next start; put the older one back: they go back
- [ ] A lamp "not in place" with no reason counts as Missing, not Stolen

## His nine changes after testing 1.8 (1.9)

- [ ] 1. The Premium Project desktop icon opens a "Starting Premium Project..." page at once (the card app's), which opens the app by itself when it is ready
- [ ] 2. Sign out (bottom of the side menu, or the door icon) opens a page with Save and close the app, Only sign out, and Cancel. Save and close shows its steps, then says the app has stopped
- [ ] 3. Home shows four cards in the order of the work: captured in SW Maps, at the upload check, to review, final approved. A card with nothing in it says "None" in words; empty cards (justifications, risk mix) don't fill the page with zeros
- [ ] 4. A lamp page shows five tiles, one per core check: lamp number, community, pin, photos, condition. Each says "Looks right", "Have a look" or "Problem", what was found, and how many flags are left to decide
- [ ] 5. Lamps still at the upload check show on Home and on the lamp map; the route replay works for them; each lamp page's map shows the lamps around it and the enumerator's route that day (orange line, numbered stops)
- [ ] 6. No step reassigns a lamp to a field assistant (they are not assigned to lamps)
- [ ] 7. Checks on by default: lamp number reader, lamp condition at installation, pin far from the community, same pin twice, same photo on two lamps (plus community and lamp number checks that are always on). Off unless switched on in Settings: weak GPS, travel between lamps, tamper, place list, no pole. A lamp whose condition is "Bad" or "Poor" is flagged
- [ ] 8. The side menu has sections (Installation report, First-year monitoring, Field team, Reports and proof, Setup); each entry is one task with at most four tabs
- [ ] 9. Breadcrumbs read Solar Light > section > task > page; a lamp or survey page has a Back button that returns to the page it was opened from (the queue, the map, a profile, Home)

## Fixes from the 1.7 test (1.8)

- [ ] Upload a SW Maps zip (for example 5 lamps, 10 photos) and press Import: it is saved in a second or two, the page opens with an orange progress line ("Checking photos ... 2 / 5 lamps"), and the results show by themselves when the checks finish
- [ ] Every table shows all its rows: review queue, justifications, scorecards, follow-up visits, users, reports and the rest
- [ ] Log-in page looks like the card app's: ofi logo on a white card, ofi purple behind it, Century Gothic
- [ ] Lamp map, the map on Home and the small map on each lamp page show a real street map (Satellite in the top-right switch), fitted to the pins; pins keep their colours and numbers; without internet the pins still show and a note says the map can't load
- [ ] Side menu: "Premium Project" shows whole, never under the pin or close buttons; the bottom shows your name, role, Sign out, version and Tour on two short lines
- [ ] No text or card runs over its box, nothing sits on top of anything else, and page tabs stay on one row, at 1366 x 768 and 1920 x 1080 (GitHub checks this on every pull request in a real browser with a Century Gothic-like font)

## Left out on purpose (as agreed)

- Two-step approval rules beyond the roles.
- Lamp health warnings and a visit route planner: the current SW Maps template doesn't collect what they need.
- Card-only parts that don't apply to lamps: OFIS, face and ID checks, cards, Annex 2 and distribution planning.
