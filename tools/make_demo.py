"""Make a set of SAMPLE files to try Premium Project with, without real data.

    python tools/make_demo.py demo_files

Writes, into the folder you name:
  1_allocation_SAMPLE.xlsx           lamps allocated per community (3 communities)
  2_installation_SAMPLE.zip          an SW Maps export on the approved Solar Light template, 30 lamps,
                                     with a few planted problems (same lamp twice, far pin, reused photo,
                                     missing photo, weak GPS, a lamp reported not working)
  3_monitoring_template_SAMPLE.swmt  a sample first-year monitoring template (SW Maps format)
  4_monitoring_3months_SAMPLE.zip    a 3-month monitoring export on that template, 14 visits
  5_install_dates_SAMPLE.xlsx        date installed for each lamp
  6_farmer_list_SAMPLE.xlsx          farmer name for each lamp

Every name, place and photo in these files is made up. Nothing here is real project data.
"""
import io
import random
import sqlite3
import sys
import tempfile
import uuid
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import openpyxl
from PIL import Image, ImageDraw

INST_LAYER = "MALP_-_Solar_Light_Project_-_23_24"
INST_HEAD = ("ID,Remarks,Time,Geometry,Latitude,Longitude,X,Y,Elevation,Ortho Height,Instrument Ht,Fix ID,Speed,Bearing,Horizontal Accuracy,"
             "Vertical Accuracy,PDOP,HDOP,VDOP,Satellites in View,Satellites in Use,Trainer ID,Trainer Name,Farmer Group,Community,"
             "Lamp Batch Number,Lamp current condition - Farmer feedback and self evaluation,Further comment,"
             "Lamp Picture - Full Picture (Farmer can be close),Lamp Picture - Up Close")
COMMS = [  # name, group, lat, lon, allocated, field assistant, trainer id
    ("Riverside", "NORTH", 9.1402, 5.3701, 12, "Kemi Adebayo", 121233),
    ("Hilltop", "NORTH", 9.1795, 5.4102, 10, "Tunde Ojo", 121240),
    ("Palm Grove", "SOUTH", 9.2501, 5.4899, 10, "Bisi Alade", 121251),
]
FIRST = ["Adewale", "Funmi", "Yusuf", "Grace", "Segun", "Aisha", "Kunle", "Ngozi", "Ibrahim", "Bukola", "Femi", "Halima", "Tope", "Chidi", "Ronke"]
LAST = ["Oladele", "Bello", "Ajayi", "Okafor", "Adeniyi", "Ibikunle", "Lawal", "Eze", "Ogunleye", "Salami"]


def photo(num, kind, seed):
    """A made-up photo: sky, ground, a house, a pole and a lamp with its number plate."""
    rnd = random.Random(seed)
    sky = (rnd.randint(150, 215), rnd.randint(190, 235), rnd.randint(215, 250))
    im = Image.new("RGB", (480, 640), sky)
    d = ImageDraw.Draw(im)
    hz = rnd.randint(260, 520)                              # horizon height differs per photo
    d.rectangle([0, hz, 480, 640], fill=(rnd.randint(110, 170), rnd.randint(150, 200), rnd.randint(80, 130)))
    for _ in range(rnd.randint(3, 7)):                      # trees and bushes in different places
        tx, ty, r = rnd.randint(-40, 520), rnd.randint(hz - 140, hz + 60), rnd.randint(25, 90)
        d.ellipse([tx - r, ty - r, tx + r, ty + r], fill=(rnd.randint(30, 80), rnd.randint(90, 140), rnd.randint(30, 70)))
    hx = rnd.randint(0, 260)
    d.rectangle([hx, hz - 70, hx + rnd.randint(90, 180), hz + 20], fill=(rnd.randint(170, 220), rnd.randint(130, 170), rnd.randint(90, 130)))
    d.polygon([(hx - 10, hz - 65), (hx + 60, hz - 130), (hx + 160, hz - 65)], fill=(rnd.randint(110, 160), rnd.randint(60, 100), 50))
    px = rnd.randint(240, 400)
    d.rectangle([px, 120, px + 16, hz + 60], fill=(70, 72, 78))
    d.rectangle([px - 30, 100, px + 40, 122], fill=(43, 58, 85))
    if kind == "close":
        im = im.crop((px - 150, 120, px + 165, 540)).resize((480, 640))
        d = ImageDraw.Draw(im)
        d.rectangle([150, 260, 330, 350], fill=(255, 255, 255), outline=(30, 30, 30), width=3)
        try:
            d.text((175, 285), num, fill=(10, 10, 10), font_size=48)
        except TypeError:                                  # older Pillow
            d.text((200, 300), num, fill=(10, 10, 10))
    else:
        d.rectangle([px - 12, 300, px + 22, 318], fill=(255, 255, 255), outline=(30, 30, 30))
        d.text((px - 9, 302), num, fill=(10, 10, 10))
    for _ in range(400):                                   # a little noise so no two photos are identical
        x, y = rnd.randint(0, im.width - 1), rnd.randint(0, im.height - 1)
        im.putpixel((x, y), (rnd.randint(0, 255), rnd.randint(0, 255), rnd.randint(0, 255)))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=80)
    return b.getvalue()


def allocation_xlsx():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Premium allocation SAMPLE"
    ws.append(["SAMPLE DATA: made up for trying the app"])
    ws.append(["Farmer group", "New Assigned Community", "Old Assigned Community", "State(LGA)", "Status",
               "Lamps Allocated Based on Total farmer", "Lamps Allocated Based on Total Assigned Premium"])
    for name, grp, _, _, n, _, _ in COMMS:
        ws.append([grp.title(), name, name, "Sample State(Sample LGA)", "Casted", n + 2, n])
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def lamps():
    """(num, community, group, lat, lon, fa, trainer id, when) for every lamp, in capture order."""
    out = []
    day = datetime(2026, 11, 24, 9, 0)
    rnd = random.Random(7)
    for ci, (name, grp, lat, lon, n, fa, tid) in enumerate(COMMS):
        t = day + timedelta(days=ci)
        for i in range(n):
            num = f"{ci + 1}{i + 1:02d}".rjust(4, "0")
            t += timedelta(minutes=rnd.randint(6, 14))
            out.append([num, name, grp, round(lat + rnd.uniform(-0.0022, 0.0022), 6), round(lon + rnd.uniform(-0.0022, 0.0022), 6), fa, tid, t])
    return out


def installation_zip(ls):
    rows, media = [], {}
    rnd = random.Random(3)
    reuse = None
    for i, (num, comm, grp, lat, lon, fa, tid, t) in enumerate(ls, 1):
        acc, cond, comment = round(rnd.uniform(1.2, 4.5), 1), "Good - Lights up at night", ""
        full = f"SAMPLE_{t:%Y%m%d_%H%M}01{i:03d}.jpg"
        close = f"SAMPLE_{t:%Y%m%d_%H%M}31{i:03d}.jpg"
        media[full] = photo(num, "full", i)
        media[close] = photo(num, "close", i + 500)
        if num == "0110":                      # pin far from the other Riverside lamps
            lat, lon = round(lat + 0.0072, 6), lon
        if num == "0203":
            reuse = media[close]
        if num == "0204":                      # the Up close photo of 0203 used again
            media[close] = reuse
        if num == "0207":                      # photo named in the record but not in the export
            del media[close]
        if num == "0302":
            acc = 18.4                         # weak GPS
        if num == "0306":
            cond, comment = "Bad - Not working", "Farmer says it stopped after two nights"
        rows.append(f"{i}.0,,{t:%m/%d/%Y %H:%M:%S}.000 GMT+01:00,POINT Z (0 0 0),{lat},{lon},0,0,350,0,0,1.0,0,0,{acc},4,1,1,1,30,22,"
                    f"{tid},{fa},{grp},{comm},{num},{cond},{comment},{full},{close}")
    n = len(ls) + 1                             # lamp 0105 captured a second time, 40 minutes later
    num, comm, grp, lat, lon, fa, tid, t = ls[4]
    t2 = t + timedelta(minutes=40)
    full, close = f"SAMPLE_{t2:%Y%m%d_%H%M}02{n:03d}.jpg", f"SAMPLE_{t2:%Y%m%d_%H%M}32{n:03d}.jpg"
    media[full], media[close] = photo(num, "full", 900), photo(num, "close", 901)
    rows.append(f"{n}.0,,{t2:%m/%d/%Y %H:%M:%S}.000 GMT+01:00,POINT Z (0 0 0),{lat + 0.0003:.6f},{lon},0,0,350,0,0,1.0,0,0,2.1,4,1,1,1,30,22,"
                f"{tid},{fa},{grp},{comm},{num},Good - Lights up at night,,{full},{close}")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr(f"SAMPLE_{INST_LAYER}.csv", "\r\n".join([INST_HEAD] + rows) + "\r\n")
        z.writestr("SAMPLE_FEATURE_POINTS.csv", "Layer,Time,Lat,Lon\r\n")
        for k, v in media.items():
            z.writestr(f"Media/{k}", v)
    return b.getvalue()


MON_LAYER = "Solar Light first-year monitoring SAMPLE"
MON_FIELDS = [("Lamp Number", "TEXT", ""), ("Enumerator Name", "TEXT", ""), ("Farmer Name", "TEXT", ""), ("Community", "TEXT", ""),
              ("Still in place", "OPTIONS", "---||Yes||No - gone||Moved"),
              ("Lamp state", "OPTIONS", "---||Working||Dim||Faulty||Damaged||Removed||Stolen"),
              ("Hours of light per night", "NUMERIC", ""), ("Battery", "OPTIONS", "---||Good||Weak||Dead"),
              ("Damage", "OPTIONS", "---||None||Cracked panel||Broken bulb||Cable cut"),
              ("Use case", "TEXT", ""), ("Feedback from the household", "TEXT", ""), ("Monitoring photo", "PHOTO", "")]


def monitoring_swmt():
    tmp = Path(tempfile.mkdtemp()) / "t.swmt"
    con = sqlite3.connect(tmp)
    con.executescript("""
    CREATE TABLE template_info(attr TEXT, value TEXT);
    CREATE TABLE project_attributes(attr TEXT,value TEXT,data_type TEXT,field_choices TEXT,required_field INTEGER,field_length INTEGER);
    CREATE TABLE feature_layers(uuid TEXT,name TEXT,group_name TEXT,geom_type TEXT,point_symbol TEXT,color INTEGER,fill_color INTEGER,line_width INTEGER,label_field_id TEXT,active INTEGER,drawn INTEGER,png_symbol BLOB);
    CREATE TABLE attribute_fields(uuid TEXT,layer_id TEXT,field_name TEXT,data_type TEXT,field_choices TEXT);""")
    lid = str(uuid.uuid4())
    con.execute("insert into template_info values('template_name','SAMPLE monitoring')")
    con.execute("insert into feature_layers values(?,?,?,?,?,?,?,?,?,?,?,?)", (lid, MON_LAYER, "", "POINT", "0", -6582454, 1352372042, 3, "", 1, 0, None))
    for f, t, c in MON_FIELDS:
        con.execute("insert into attribute_fields values(?,?,?,?,?)", (str(uuid.uuid4()), lid, f, t, c))
    con.commit()
    con.close()
    return tmp.read_bytes()


def monitoring_zip(ls, farmers):
    head = ("ID,Remarks,Time,Geometry,Latitude,Longitude,X,Y,Elevation,Ortho Height,Instrument Ht,Fix ID,Speed,Bearing,Horizontal Accuracy,"
            "Vertical Accuracy,PDOP,HDOP,VDOP,Satellites in View,Satellites in Use," + ",".join(f for f, _, _ in MON_FIELDS))
    rnd = random.Random(11)
    plan = {"0101": ("Yes", "Working", 9, "Good", "None"), "0102": ("Yes", "Working", 8, "Good", "None"), "0103": ("Yes", "Dim", 3, "Weak", "None"),
            "0104": ("Yes", "Working", 10, "Good", "None"), "0105": ("Yes", "Working", 9, "Good", "None"), "0106": ("No - gone", "Stolen", "", "", "None"),
            "0107": ("Yes", "Working", 7, "Good", "None"), "0108": ("Yes", "Damaged", 0, "Dead", "Cracked panel"),
            "0201": ("Yes", "Working", 9, "Good", "None"), "0202": ("Yes", "Working", 8, "Good", "None"), "0203": ("Yes", "Faulty", 2, "Weak", "None"),
            "0204": ("Yes", "Working", 10, "Good", "None"), "0205": ("Yes", "Working", 9, "Good", "None"), "0206": ("Moved", "Working", 6, "Good", "None")}
    uses = ["Children studying, home lighting", "Home lighting, cooking", "Shop or trade at night", "Security outside, home lighting", "Farm work or processing"]
    by = {x[0]: x for x in ls}
    rows, media = [], {}
    t = datetime(2027, 2, 25, 9, 0)
    for i, (num, (still, state, hrs, bat, dmg)) in enumerate(plan.items(), 1):
        _, comm, grp, lat, lon, fa, _, _ = by[num]
        t += timedelta(minutes=rnd.randint(8, 20))
        ph = f"SAMPLE_{t:%Y%m%d_%H%M}05{i:03d}.jpg" if state not in ("Stolen", "Removed") else ""
        if ph:
            media[ph] = photo(num, "full", 2000 + i)
        rows.append(f"{i}.0,,{t:%m/%d/%Y %H:%M:%S}.000 GMT+01:00,POINT Z (0 0 0),{lat + rnd.uniform(-0.0002, 0.0002):.6f},{lon:.6f},0,0,350,0,0,1.0,0,0,"
                    f"{rnd.uniform(1.5, 4):.1f},4,1,1,1,30,22,{num},{fa},{farmers.get(num, '')},{comm},{still},{state},{hrs},{bat},{dmg},"
                    f"\"{rnd.choice(uses) if state != 'Stolen' else ''}\",{'Thank you' if state == 'Working' else 'Please repair'},{ph}")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("SAMPLE_" + MON_LAYER.replace(" ", "_") + ".csv", "\r\n".join([head] + rows) + "\r\n")
        for k, v in media.items():
            z.writestr(f"Media/{k}", v)
    return b.getvalue()


def sheet(title, head, rows):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title
    ws.append(head)
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def main(folder):
    out = Path(folder)
    out.mkdir(parents=True, exist_ok=True)
    ls = lamps()
    rnd = random.Random(5)
    farmers = {x[0]: f"{rnd.choice(FIRST)} {rnd.choice(LAST)}" for x in ls}
    files = {
        "1_allocation_SAMPLE.xlsx": allocation_xlsx(),
        "2_installation_SAMPLE.zip": installation_zip(ls),
        "3_monitoring_template_SAMPLE.swmt": monitoring_swmt(),
        "4_monitoring_3months_SAMPLE.zip": monitoring_zip(ls, farmers),
        "5_install_dates_SAMPLE.xlsx": sheet("Install dates", ["Lamp number", "Date installed"],
                                             [[x[0], (x[7] + timedelta(days=1)).date()] for x in ls]),
        "6_farmer_list_SAMPLE.xlsx": sheet("Farmers", ["Lamp number", "Farmer name", "Community"], [[x[0], farmers[x[0]], x[1]] for x in ls]),
    }
    for k, v in files.items():
        (out / k).write_bytes(v)
    print(f"Wrote {len(files)} sample files to {out.resolve()}")
    return out


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "demo_files")
