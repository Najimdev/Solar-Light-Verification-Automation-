# Premium Project: acceptance tick list

Tick each line when it works on your laptop. Lines marked **(sample)** are easiest to check with the
sample files: double-click `start_demo.bat`, then upload the files in `demo_files` in the order of
their numbers. Your real data stays in its own folder and is never touched by the sample app.

Anything loading shows the prepaid card app's cue: a thin moving bar at the top, and a spinner on the
button you pressed.

## Starting

- [ ] `start.bat` opens the app in the browser at `http://127.0.0.1:5057/` (first run installs the packages, including the two new ones: reportlab and pyzipper)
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

- [ ] Your name (it goes on decisions, the audit trail and email sign-offs)
- [ ] A switch for every check; the count of checks on; the no-pole check list
- [ ] Rounds (months after install), round window, number reader confidence
- [ ] Place list download for the community check

## Left out on purpose (as agreed)

- Logins, two-step approval and sharing between laptops: the app is single user, on this laptop only.
