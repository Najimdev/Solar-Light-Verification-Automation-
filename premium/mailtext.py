"""Email wording shared by every draft the app makes.

Each draft follows the same etiquette: a clear subject that says the action and the deadline, a greeting,
one line on why we are writing, a summary table ("At a glance") so the reader has the numbers and the
reply-by date before any detail, the facts in tables, numbered asks with specific questions, what happens
next, the attachments, a thank-you, a full sign-off and a privacy note.

Good-practice rules kept here, so every email gets them:
  * the summary comes first; long lists are cut to MAX_ROWS in the body and the attachment has the rest;
  * numbers are right-aligned and a totals row is bold;
  * the HTML is plain tables with inline styles (Outlook's renderer ignores most CSS), 680 px wide at most,
    with a hidden preview line for the inbox and a plain-text version of everything;
  * no tracking and nothing that needs the internet to display. The only pictures are charts embedded in the
    email itself (the group status donut), always with the same numbers in a table beside them, so a mail app
    that hides pictures loses nothing.
Nothing here sends mail; it only returns text for an .eml draft the reviewer checks in Outlook.
"""
import html
import re
from datetime import date, datetime, timedelta

PURPLE, ORANGE, INK, MUTED = "851C66", "F28B2D", "2B1B2E", "7A6676"
TEAM = "M&E team, Premium Project"
MAX_ROWS = 40          # rows of one table shown in the email body; the attachment always has every row
FONT = "'Century Gothic',CenturyGothic,'Segoe UI',Arial,sans-serif"
PRIVACY = ("This email and its attachments contain farmers' personal data. Please share them only with the "
           "field officers involved and do not forward them outside the project.")


def esc(v):
    if isinstance(v, datetime):
        v = f"{v:%d %b %Y %H:%M}"
    elif isinstance(v, date):
        v = f"{v:%d %b %Y}"
    return html.escape("" if v is None else str(v))


def working_days(n, start=None):
    d = start or date.today()
    while n > 0:
        d += timedelta(days=1)
        if d.weekday() < 5:
            n -= 1
    return d


def due_text(given="", days=3):
    """Reply-by date as words. A typed date (2026-11-14 or free text) wins; otherwise n working days from today."""
    given = (given or "").strip()
    if given:
        try:
            return f"{datetime.strptime(given[:10], '%Y-%m-%d'):%A %d %B %Y}"
        except ValueError:
            return given
    return f"{working_days(days):%A %d %B %Y}"


def short_date(text):
    """"Monday 16 November 2026" as "Mon 16 Nov" for a subject line; anything typed by hand is kept as typed."""
    try:
        return f"{datetime.strptime(str(text).strip(), '%A %d %B %Y'):%a %d %b}"
    except ValueError:
        return str(text).strip()


def plural(n, word, many=None):
    return f"{n} {word if n == 1 else (many or word + 's')}"


# What to ask the field team, by what the review found. First match per rule; one question per rule.
QUESTIONS = [
    (r"different people|does not match|does not look like|no face|looks (male|female)|face match",
     "Is the person in the picture the registered farmer? If someone collected the card on the farmer's behalf, "
     "who were they, how are they related to the farmer, and is there a signed authorisation letter with their ID?"),
    (r"attestation",
     "Please send a clear photo of the attestation form, fully completed and signed or thumb-printed by the farmer."),
    (r"\bid\b|id photo|id type|id card",
     "Please send a clear photo of the farmer's valid ID and confirm the ID type."),
    (r"pin is|km from|captured as on the farm|captured at the farmer's house|captured at an ims office|same spot|"
     r"card given in|no gps|location",
     "Where exactly was the card handed over (the farm, the farmer's house, an IMS office or a community), and why "
     "is the GPS pin away from that place?"),
    (r"seconds after|officer moved|farmers that day|working hours",
     "The capture times suggest the officer moved faster than is possible between farmers. Was each farmer met in "
     "person, at what time, and was the capture done on the spot?"),
    (r"card number|card code|reallocated|owner card",
     "Which card number did the farmer receive? Please send a photo of the card (cover the PIN) and confirm it is "
     "with the right farmer."),
    (r"captured \d+ times|is \d+% the same as the one for|reused|same photo",
     "Why was this farmer, or the same photo, captured more than once? Tell us which capture is the correct one."),
    (r"\bage\b|gender",
     "Please confirm the farmer's age and gender from their ID. If our register is wrong, say so and we will correct it."),
    (r"name .* does not match|\bname\b",
     "Please confirm the farmer's full name exactly as on their ID."),
    (r"group|code prefix|not in annex|farmer code|ofis code",
     "Please confirm the farmer's group and farmer code."),
    (r"blank|missing|could not be opened",
     "Please supply the missing details or photos listed, or recapture the farmer in SW Maps."),
]
FALLBACK_Q = "Please explain what happened and send any proof you have."


GENERIC = QUESTIONS[-1][1]


def questions_for(reasons):
    """The questions that fit these findings. The general "missing details" question is asked only for a finding
    no specific question covers."""
    out = []
    for reason in reasons or []:
        t = reason.lower()
        hit = [q for pat, q in QUESTIONS[:-1] if re.search(pat, t)]
        if not hit:
            hit = [GENERIC] if re.search(QUESTIONS[-1][0], t) else [FALLBACK_Q]
        out += [q for q in hit if q not in out]
    if FALLBACK_Q in out and len(out) > 1:
        out.remove(FALLBACK_Q)
        out.append(FALLBACK_Q)
    return out or [FALLBACK_Q]


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _cell(v):
    if not isinstance(v, (list, tuple)):
        return esc(v)
    if len(v) == 1:
        return esc(v[0])
    return "".join(f'<div style="margin:0 0 4px">{i}. {esc(x)}</div>' for i, x in enumerate(v, 1))


def _cut(rows, max_rows):
    """(rows shown, how many were left out). Long lists are cut in the email body; the attachment has them all."""
    rows = list(rows)
    if max_rows and len(rows) > max_rows:
        return rows[:max_rows], len(rows) - max_rows
    return rows, 0


def _table_html(heads, rows, foot=None, max_rows=MAX_ROWS):
    rows, left = _cut(rows, max_rows)
    right = [bool(rows) and all(_num(r[i]) or r[i] in (None, "") for r in rows if i < len(r))
             and any(_num(r[i]) for r in rows if i < len(r)) for i in range(len(heads))]

    def al(i):
        return "right" if i < len(right) and right[i] else "left"
    th = "".join(f'<th scope="col" align="{al(i)}" style="background:#{PURPLE};color:#ffffff;text-align:{al(i)};'
                 f'padding:7px 9px;font-weight:600;font-size:12px;font-family:{FONT};border:1px solid #{PURPLE}">'
                 f'{esc(h)}</th>' for i, h in enumerate(heads))
    trs = []
    for n, r in enumerate(rows):
        bg = "#FBF6FA" if n % 2 else "#ffffff"
        tds = "".join(f'<td align="{al(i)}" valign="top" style="border:1px solid #E3D7E0;padding:7px 9px;'
                      f'text-align:{al(i)};font-size:12px;font-family:{FONT};color:#{INK}">' + _cell(v) + "</td>"
                      for i, v in enumerate(r))
        trs.append(f'<tr style="background:{bg}">{tds}</tr>')
    if left:
        trs.append(f'<tr><td colspan="{len(heads)}" style="border:1px solid #E3D7E0;padding:7px 9px;font-size:12px;'
                   f'font-family:{FONT};color:#{MUTED};background:#FFF7EE"><i>and {left} more: the attached '
                   f'workbook lists every one.</i></td></tr>')
    if foot:
        tds = "".join(f'<td align="{al(i)}" style="border:1px solid #E3D7E0;border-top:2px solid #{PURPLE};'
                      f'padding:7px 9px;text-align:{al(i)};font-size:12px;font-family:{FONT};font-weight:700;'
                      f'background:#F6EAF2;color:#{INK}">' + _cell(v) + "</td>" for i, v in enumerate(foot))
        trs.append(f"<tr>{tds}</tr>")
    return ('<table role="table" cellpadding="0" cellspacing="0" border="0" width="100%" '
            'style="border-collapse:collapse;width:100%;margin:6px 0 16px">'
            f'<tr>{th}</tr>{"".join(trs)}</table>')


def _summary_html(title, pairs):
    """The summary block: label on the left, value on the right, so the reader has the whole picture in a few lines."""
    trs = []
    for label, value in pairs:
        key = str(label).lower().startswith(("reply by", "respond by", "due"))
        trs.append(
            f'<tr><th scope="row" align="left" valign="top" width="38%" style="background:#F6EAF2;color:#{PURPLE};'
            f'text-align:left;padding:7px 10px;font-weight:600;font-size:12px;font-family:{FONT};'
            f'border:1px solid #E3D7E0;width:38%">{esc(label)}</th>'
            f'<td valign="top" style="padding:7px 10px;font-size:13px;font-family:{FONT};border:1px solid #E3D7E0;'
            f'color:#{"B5600F" if key else INK};font-weight:{"700" if key or _num(value) else "400"}">{_cell(value)}</td></tr>')
    return (f'<p style="margin:16px 0 4px;color:#{PURPLE};font-weight:700;font-family:{FONT}">{esc(title)}</p>'
            '<table role="table" cellpadding="0" cellspacing="0" border="0" width="100%" '
            f'style="border-collapse:collapse;width:100%;max-width:560px;margin:6px 0 16px">{"".join(trs)}</table>')


def _summary_plain(title, pairs):
    w = max((len(str(k)) for k, _ in pairs), default=0)
    out = [title.upper(), ""]
    for k, v in pairs:
        v = "; ".join(str(x) for x in v) if isinstance(v, (list, tuple)) else esc(v) if isinstance(v, (date, datetime)) else v
        out.append(f"  {str(k).ljust(w)} : {'' if v is None else v}")
    return out + [""]


def _table_plain(heads, rows, foot=None, max_rows=MAX_ROWS):
    """Plain-text version of a table, easy to read in any mail app: one block per row."""
    def txt(v):
        return "" if v is None else esc(v) if isinstance(v, (date, datetime)) else str(v)
    rows, left = _cut(rows, max_rows)
    more = [f"  ... and {left} more: the attached workbook lists every one."] if left else []
    total = (["  " + " | ".join(f"{h.lower()} {txt(v)}" if i else txt(v).upper()
                                for i, (h, v) in enumerate(zip(heads, foot)) if txt(v))] if foot else [])
    out = []
    if len(heads) == 1:
        return [f"  - {txt(r[0])}" for r in rows] + more
    if len(heads) == 2 and not any(isinstance(v, (list, tuple)) for r in rows for v in r):
        return [f"  - {txt(r[0])}: {txt(r[1])}" for r in rows] + more + total
    if not any(isinstance(v, (list, tuple)) for r in rows for v in r):
        return ["  - " + txt(r[0]) + ": " + " | ".join(f"{h.lower()} {txt(v)}" for h, v in zip(heads[1:], r[1:]) if txt(v))
                for r in rows] + more + total
    for r in rows:
        lead = [txt(v) for v, h in zip(r[:2], heads[:2])]
        out.append("  * " + "  ".join(x for x in lead if x))
        for h, v in zip(heads[2:], r[2:]):
            if isinstance(v, (list, tuple)):
                if v:
                    out.append(f"      {h}:")
                    out += [f"        {i}. {x}" for i, x in enumerate(v, 1)]
            elif txt(v):
                out.append(f"      {h}: {txt(v)}")
        out.append("")
    return out + more + total


def top_counts(items, n=3):
    """"Location (4), Photo (2), ID card (1)" from a list of labels: the most common first."""
    from collections import Counter
    c = Counter(x for x in items if x)
    return ", ".join(f"{k} ({v})" for k, v in c.most_common(n)) + (f" and {len(c) - n} more" if len(c) > n else "")


def letter(greeting, intro, sender, *, summary=None, summary_title="At a glance", sections=(), asks=(),
           ask_title="What we need from you", due=None, next_steps=None, attachments=(), closing=None,
           preview=None, max_rows=MAX_ROWS):
    """(plain, html).
    summary: list of (label, value) shown as a table straight after the opening lines; when there is a reply-by
             date it is added as the last line, so every email that carries data starts with its summary.
    sections: list of (heading or None, paragraphs list, table or None); a table is (heads, rows) or
              (heads, rows, totals row), or a ready-made block {"html": ..., "plain": [lines]} such as a chart."""
    summary = list(summary or [])
    if summary and due and not any(str(k).lower().startswith(("reply by", "respond by")) for k, _ in summary):
        summary.append(("Reply by", due))
    preview = preview or " ".join(x for x in ((f"Reply by {due}." if due else ""), (intro[1] if len(intro) > 1 else
                                                                                   intro[0] if intro else "")) if x)
    P = [greeting, ""]
    H = [f'<div style="display:none;font-size:1px;line-height:1px;max-height:0;max-width:0;opacity:0;overflow:hidden;'
         f'mso-hide:all">{esc(preview[:180])}</div>', f"<p>{esc(greeting)}</p>"]
    for para in intro:
        P += [para, ""]
        H.append(f"<p>{esc(para)}</p>")
    if summary:
        P += _summary_plain(summary_title, summary)
        H.append(_summary_html(summary_title, summary))
    for heading, paras, table in sections:
        if heading:
            P += [heading.upper(), ""]
            H.append(f'<p style="margin:16px 0 4px;color:#{PURPLE};font-weight:700">{esc(heading)}</p>')
        for para in paras or ():
            P += [para, ""]
            H.append(f"<p>{esc(para)}</p>")
        if isinstance(table, dict):         # a ready-made block, e.g. a chart: {"html": ..., "plain": [lines]}
            P += list(table.get("plain") or []) + [""]
            H.append(table.get("html") or "")
        elif table:
            P += _table_plain(*table, max_rows=max_rows) + [""]
            H.append(_table_html(*table, max_rows=max_rows))
    if asks:
        P += [ask_title.upper() + (f" (by {due})" if due else ""), ""]
        P += [f"{i}. {a}" for i, a in enumerate(asks, 1)] + [""]
        H.append(f'<p style="margin:16px 0 4px;color:#{PURPLE};font-weight:700">{esc(ask_title)}'
                 + (f' <span style="color:#B5600F">by {esc(due)}</span>' if due else "") + "</p>")
        H.append('<ol style="margin:4px 0 12px 22px;padding:0">' + "".join(f'<li style="margin:4px 0">{esc(a)}</li>'
                                                                         for a in asks) + "</ol>")
    if next_steps:
        P += ["WHAT HAPPENS NEXT", "", next_steps, ""]
        H.append(f'<p style="margin:16px 0 4px;color:#{PURPLE};font-weight:700">What happens next</p><p>{esc(next_steps)}</p>')
    if attachments:
        P += ["Attached:"] + [f"  - {a}" for a in attachments] + [""]
        H.append("<p style=\"margin:16px 0 4px\"><b>Attached</b></p><ul style=\"margin:0 0 12px 22px;padding:0\">"
                 + "".join(f"<li>{esc(a)}</li>" for a in attachments) + "</ul>")
    closing = closing or ("If anything is unclear, or you need more time for a particular farmer, please reply to "
                          "this email before the date above. Thank you for your support.")
    P += [closing, "", "Kind regards,", "", sender or "", TEAM, "", "--", PRIVACY]
    H.append(f"<p>{esc(closing)}</p><p>Kind regards,</p><p><b>{esc(sender)}</b><br>"
             f'<span style="color:#{MUTED}">{esc(TEAM)}</span></p>'
             f'<p style="margin-top:18px;border-top:1px solid #E3D7E0;padding-top:8px;font-size:11px;color:#{MUTED}">'
             f"{esc(PRIVACY)}</p>")
    # one 680 px column: comfortable to read in Outlook's reading pane and on a wide monitor alike
    rich = ('<table role="presentation" cellpadding="0" cellspacing="0" border="0" width="100%" style="width:100%">'
            '<tr><td align="left"><table role="presentation" cellpadding="0" cellspacing="0" border="0" width="680" '
            f'style="width:100%;max-width:680px"><tr><td style="font-family:{FONT};font-size:13px;line-height:1.5;'
            f'color:#{INK}">' + "".join(H) + "</td></tr></table></td></tr></table>")
    return "\n".join(P), rich
