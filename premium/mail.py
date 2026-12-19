"""Email drafts in the premium mail design.

The wording and layout come from premium/mailtext.py, a copy of the prepaid card app's own mail module
(Prepaid-Card-Automation, mailtext.py), so every mail looks like the other premium mails: the summary table
first, purple headings, numbered asks with the reply-by date, what happens next, attachments and the
privacy note. The .eml writer is the card app's too (reports._build_eml): Outlook opens the file as an
unsent draft. Nothing here sends mail.
"""
import html
import mimetypes
import os
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path

from . import mailtext as M


def build_eml(to, cc, subject, plain, rich, attachments=()):
    """An unsent .eml draft (X-Unsent: 1), as in the prepaid card app."""
    msg = EmailMessage()
    msg["To"] = to or ""
    if cc:
        msg["Cc"] = cc
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["X-Unsent"] = "1"      # Outlook opens this as a draft ready to send
    msg["Content-Language"] = "en"
    msg.set_content(plain)
    msg.add_alternative(
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{html.escape(subject)}</title></head>"
        '<body style="margin:0;padding:12px;background:#ffffff;font-family:\'Century Gothic\',\'Segoe UI\',Arial,'
        f'sans-serif;font-size:13px;color:#2B1B2E">{rich}</body></html>', subtype="html")
    for a in attachments or ():
        path, name = (a if isinstance(a, tuple) else (a, Path(a).name))
        if not path or not Path(path).exists():
            continue
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        maintype, subtype = ctype.split("/")
        msg.add_attachment(Path(path).read_bytes(), maintype=maintype, subtype=subtype, filename=name)
    return bytes(msg)


def preview_doc(rich):
    """The same page the card app shows in its draft preview (an iframe srcdoc)."""
    return '<!doctype html><meta charset="utf-8"><body style="margin:12px">' + rich + "</body>"


def open_in_mail(path):
    """Opens an .eml draft in the mail app on this computer (Outlook on Windows), as the card app does.
    Nothing is sent until the reviewer presses Send. Returns False where that isn't possible."""
    if os.name != "nt" or os.environ.get("SOLAR_NO_OPEN") == "1":
        return False
    try:
        os.startfile(str(path))            # noqa: S606  (local file we just wrote)
        return True
    except OSError:
        return False


def team(project_name):
    return f"M&E team, {project_name}"


def letter(project_name, *a, **k):
    """mailtext.letter with the project's team name in the sign-off."""
    old = M.TEAM
    M.TEAM = team(project_name)
    try:
        return M.letter(*a, **k)
    finally:
        M.TEAM = old


# ------------------------------------------------------------------ the kinds of mail the app drafts
def followup(project_name, sender, fa, comm, group, rnd_name, rows, visited, total, planned, due):
    """rows: [pole, farmer, state at last visit, planned date]."""
    subject = f"Follow-up visits, reply by {M.short_date(due)}: {M.plural(len(rows), 'lamp')} to visit - {comm}"
    plain, rich = letter(project_name, f"Dear {fa.split()[0] if fa else 'colleague'},",
                         ["I hope you and the team are well.",
                          f"{M.plural(len(rows), 'lamp')} in {comm} {'still needs its' if len(rows) == 1 else 'still need their'} visit for {rnd_name}"
                          + (f". The planned date was {planned}." if planned else ".")],
                         sender,
                         summary=[("Community", f"{comm}, {group}" if group else comm), ("Round", rnd_name),
                                  ("Visited so far", f"{visited} of {total} lamps"), ("Still to visit", M.plural(len(rows), "lamp"))],
                         sections=[("Lamps still to visit", [], (["Pole number", "Farmer", "State at the last visit", "Planned visit"], rows))],
                         asks=["Visit each lamp above and fill the monitoring survey in SW Maps, with a photo of the lamp.",
                               "If a lamp is gone or moved, take a photo of the spot and say what the farmer told you.",
                               "Upload the export named GROUP_Community_Field assistant_date, as for the installation."],
                         due=due, next_steps="Lamps still not visited after this date are listed in the weekly status to the project lead.",
                         attachments=["Follow-up list with every lamp, its farmer and its GPS pin (Excel)"])
    return subject, plain, rich


def sendback(project_name, sender, export, coordinator, lines, due):
    """lines: [lamp, what is wrong, what to do]."""
    n = len({ln[0] for ln in lines if ln[0] != "All lamps"})
    subject = f"Corrections needed by {M.short_date(due)}: {export} ({M.plural(n, 'lamp') if n else 'whole file'})"
    plain, rich = letter(project_name, f"Dear {coordinator or 'colleague'},",
                         [f"Thank you for the {export} export.",
                          "The checks found the problems below. These lamps stay out of approval until they are corrected."],
                         sender,
                         summary=[("File", export), ("Lines to correct", len(lines)), ("Lamps", n or "Whole file")],
                         sections=[("What to correct", [], (["Lamp", "What is wrong", "What to do"], lines))],
                         asks=["Make the corrections in SW Maps, or explain each line in the attached workbook.",
                               "Export the layer again with the same file name pattern.",
                               "Reply with the new export and fill the \"Corrected?\" column in the attached Excel."],
                         due=due, attachments=["Corrections workbook, one row per line"])
    return subject, plain, rich


def reminder(project_name, sender, group, items, longest, due):
    """items: [what is pending, how many, oldest days waiting]."""
    total = sum(int(i[1]) for i in items)
    subject = f"Reminder, reply by {M.short_date(due)}: {M.plural(total, 'pending item')} - {group}"
    plain, rich = letter(project_name, f"Dear {group} team,",
                         ["I hope you and the team are well.",
                          "This is a friendly reminder about items we asked for earlier that are still open on our side. If you "
                          "have already sent them, thank you; please reply with the date you sent them so we can trace them."],
                         sender,
                         summary=[("Farmer group", group), ("Items still open", total), ("Longest wait", M.plural(longest, "day"))],
                         sections=[("What is still pending", [], (["What is pending", "How many", "Oldest (days waiting)"], items,
                                                                  ("Total", total, longest)))],
                         asks=["Answer the questions listed in the attached workbook.", "Retake the photos listed and upload the export again."],
                         due=due, next_steps="Items still open after this date are escalated to the project lead in the weekly status.",
                         attachments=["Reminder workbook with every pending lamp"])
    return subject, plain, rich


def receipt(project_name, sender, fa, export, when, n, photos, match):
    subject = f"Received: {export} ({M.plural(n, 'lamp')}), checks started"
    plain, rich = letter(project_name, f"Dear {fa.split()[0] if fa else 'colleague'},",
                         [f"Thank you. We received your {export} export and the checks have started."], sender,
                         summary=[("File", export), ("Received", when), ("Lamps read", n), ("Photos read", photos), ("Template match", match)],
                         next_steps="You will hear from us within 2 working days: either all lamps are fine, or a short list of what to correct.",
                         closing="There is nothing you need to do now. Thank you for your support.")
    return subject, plain, rich


def proofpack(project_name, sender, who, comm, lga, group, rows, total, fa, contents):
    """rows: [pole, farmer, condition on file] (first few)."""
    subject = f"{comm} verification pack: {M.plural(total, 'lamp')} to check on site"
    plain, rich = letter(project_name, f"Dear {who.lower()}," if who else "Dear colleague,",
                         [f"Please find the verification pack for {comm} attached. It lists every lamp there, so you can check each one in person."],
                         sender,
                         summary=[("Community", f"{comm}, {lga}" if lga else comm), ("Farmer group", group), ("Lamps", total), ("Field assistant", fa)],
                         sections=[(f"Lamps in the pack (first {len(rows)})" if len(rows) < total else "Lamps in the pack", [],
                                    (["Pole number", "Farmer", "Condition on file"], rows))],
                         asks=["Tick each lamp on the checklist when you see it on its pole, and compare the number and the farmer.",
                               "Note anything that differs from the pack, with a photo.", "Return the signed checklist to us."],
                         next_steps="The pack is sealed. If any file in it is changed after today, the seal shows it.",
                         attachments=[contents])
    return subject, plain, rich


def grouppack(project_name, sender, group, n, flagged, check, due):
    subject = f"Answers needed by {M.short_date(due)}: {M.plural(flagged + check, 'lamp')} to explain - {group}"
    plain, rich = letter(project_name, f"Dear {group} coordinator,",
                         ["Thank you for the lamp captures.", "The checks raised the questions in the attached workbook. Please answer each one."],
                         sender,
                         summary=[("Farmer group", group), ("Lamps captured", n), ("Flagged", flagged), ("To check", check)],
                         asks=["Answer each line in the \"Answer\" column of the attached workbook.",
                               "Recapture any lamp marked Recapture, at the pole.", "Reply with the workbook."],
                         due=due, next_steps="We read your answers back into the app and approve or return each lamp.",
                         attachments=["Group pack: lamps, flags and questions (Excel)"])
    return subject, plain, rich
