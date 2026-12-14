#!/usr/bin/env python3
"""Show Greetings for Falcon Player (FPP).

Visitors book a 2-minute slot inside one of the night's shows, pick a phrase,
type a name (and optionally a gift idea). When the slot arrives the message
scrolls on a pixel overlay model, e.g.
  "Important announcement from the North Pole! Merry Christmas Johnny!
   I know you've been really wanting a toy truck for Christmas!"

Two HTTP servers, standard library only:
  * public port (default 8899): booking page + booking API. Safe to tunnel.
  * admin port  (default 8900): settings, approvals, test. LAN only.
A scheduler thread drives FPP's overlay API (FPP_API, default http://127.0.0.1).
"""

import json
import os
import re
import secrets
import sqlite3
import sys
import threading
import time
import unicodedata
import urllib.request
from datetime import date, datetime, timedelta
from html import escape as h
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlparse

PLUGIN = "fpp-plugin-greetings"
HERE = os.path.dirname(os.path.abspath(__file__))
MEDIA = os.environ.get("FPP_MEDIA", "/home/fpp/media")
CONFIG_PATH = os.environ.get("GREETINGS_CONFIG", os.path.join(MEDIA, "config", f"plugin.{PLUGIN}.json"))
DEFAULT_CONFIG_PATH = os.path.join(HERE, "default_config.json")
DB_PATH = os.environ.get("GREETINGS_DB", os.path.join(MEDIA, "plugindata", f"{PLUGIN}.db"))
FPP_API = os.environ.get("FPP_API", "http://127.0.0.1")

# Phrase lines: "Category | text". {name} is required in every phrase.
DEFAULT_PHRASES = """\
Traditional (all ages) | Hi {name}!
Traditional (all ages) | Ho ho ho, {name}!
Traditional (all ages) | Season's greetings, {name}! Peace on Earth!
Traditional (all ages) | Happy holidays {name}, from our house to yours!
Little ones | {name} is on the NICE list!
Little ones | Rudolph says hi to {name}!
Little ones | {name}, Santa is watching. Be good!
Little ones | The elves made something special for {name}!
Funny | {name}, the reindeer voted you their favorite human!
Funny | Breaking news: {name} ate Santa's cookies!
Funny | {name}, Santa says to go easy on the eggnog!
Funny | {name}, Frosty wants his carrot back!
Edgy (teens and up) | {name}, Santa checked his list twice. It's not looking good.
Edgy (teens and up) | {name}, the Elf on the Shelf has filed a report.
Edgy (teens and up) | {name}, coal prices are up. Just saying.
Edgy (teens and up) | {name}, Santa has questions about this year.
Naughty (grown-ups) | {name} is officially on the NAUGHTY list!
Naughty (grown-ups) | {name}, Santa saw what you did. All of it.
Naughty (grown-ups) | {name}, you're getting coal. And you know why.
Naughty (grown-ups) | {name}, Mrs. Claus says you've been VERY naughty!
"""

DEFAULTS = {
    "show_title": "Our Christmas Light Show",
    "display_name": "the display",  # what visitors should watch, e.g. "the chimney" or "the mega tree"
    "model": "",
    # Show schedule: a show starts every `show_every_minutes` from first to last start and runs `show_length`.
    "first_show": "16:30",
    "last_show": "21:30",
    "show_every_minutes": 30,
    "show_length": "16:38",       # mm:ss
    "message_timing": "before_after",  # "before_after" = one slot just before and one just after each show,
                                       # "between" = every slot in the breaks, "during" = while a show plays
    "pre_show_minutes": 15,       # "between" mode: window before the first show
    "post_show_minutes": 13,      # "between" mode: window after the last show
    "slot_minutes": 3,
    "slot_tail_seconds": 135,     # a slot is offered only if it starts this long before the show ends
    "max_per_slot": 1,
    "repeats_per_slot": 1,
    "season_start": "",           # YYYY-MM-DD, blank = today
    "season_end": "2027-01-01",   # inclusive
    "days_ahead": 30,
    "min_lead_minutes": 2,
    "accept_bookings": True,
    "display_enabled": True,
    "approval_required": True,
    "prefix": "Important announcement from the North Pole!",
    "phrases": DEFAULT_PHRASES,
    "allow_gift": True,
    "require_gift": True,
    "gift_template": "I know you've been really wanting {gift} for Christmas! Keep being good and Santa might just bring it!",
    "closing": "Merry Christmas from our family!",
    "max_gift_length": 30,
    "font": "FreeSansBold",
    "font_size": 22,
    "color": "#FFFFFF",
    "pixels_per_second": 30,
    "antialias": False,
    "all_caps": False,            # admin choice: show every message in CAPITALS on the display
    "overlay_state": 1,           # 1 = full override, 2 = transparent, 3 = transparent RGB
    "max_name_length": 16,
    "per_ip_per_hour": 3,
    "notify_url": "",             # POST JSON here on each new booking (e.g. a Home Assistant webhook)
    "admin_url": "",              # LAN address of the admin page, used for Approve/Deny links
    "public_url": "",             # the address visitors use (for the QR code)
    "extra_blocked_words": "",
    "public_port": 8899,
    "admin_port": 8900,
}

# ---------------------------------------------------------------- profanity filter
# Words blocked anywhere inside the text (after removing spaces, punctuation, leetspeak and repeats).
BLOCK_ANYWHERE = """
fuck phuck phuk fcuk fuq motherf mofo cunt blowjob handjob rimjob jizz cumshot dildo vibrator
buttplug pussy pusy twat titty titties boob nipple penis vagina vulva clit scrotum testicle
ballsack nutsack bollock wanker jerkoff jackoff masturb orgasm porn hentai naked sexting
threesome milf dilf slut whore hooker skank bitch biatch beotch bastard asshole arsehole
butthole dumbass jackass smartass dipshit bullshit shit shiit douche nigg nigr chink gook
wetback kike beaner jigaboo raghead towelhead tranny faggot fagot retard molest pedophile
incest bestiality hitler swastika kkk jihad terrorist suicide killyourself cocaine
""".split()
# Short words that appear inside ordinary names/words (Hancock, raccoon, grapes, therapist,
# something, Bjorn, torpedo, scrapbook, nutcracker...): blocked only as a separate word.
BLOCK_WORD = """
ass arse anal anus tit tits sex sexy gay homo lesbo dick dik dck cock cox nut nuts balls ho hoe
hoes die dead kill murder gun guns drug drugs pot weed bong blunt meth crack heroin lsd hell
damn crap piss poop poo pee fart wtf stfu omfg lmao fag fags spic nig jap paki coon rape
raped rapist nazi heil negro pedo kys bj fuk fux fck horny boner orgy wank nude
""".split()
LEET = str.maketrans({"0": "o", "1": "i", "!": "i", "|": "i", "3": "e", "4": "a", "@": "a",
                      "5": "s", "$": "s", "7": "t", "+": "t", "8": "b", "9": "g", "2": "z"})
NAME_RE = re.compile(r"^[A-Za-zÀ-ɏ][A-Za-zÀ-ɏ '\-\.]*$")
GIFT_RE = re.compile(r"^[A-Za-z0-9À-ɏ][A-Za-z0-9À-ɏ '\-\.&,]*$")

lock = threading.RLock()
_cfg = {}


def log(*a):
    print(datetime.now().strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


# ---------------------------------------------------------------- config

def load_config():
    global _cfg
    cfg = dict(DEFAULTS)
    for path in (DEFAULT_CONFIG_PATH, CONFIG_PATH):
        try:
            with open(path) as f:
                cfg.update({k: v for k, v in json.load(f).items() if k in DEFAULTS})
        except FileNotFoundError:
            pass
        except Exception as e:
            log("config read error:", path, e)
    _cfg = cfg
    return cfg


def save_config(changes):
    with lock:
        cfg = load_config()
        for k, v in changes.items():
            if k not in DEFAULTS:
                continue
            d = DEFAULTS[k]
            if isinstance(d, bool):
                v = v in (True, "true", "1", 1, "on", "yes")
            elif isinstance(d, int):
                v = int(v)
            else:
                v = str(v).replace("\r\n", "\n").strip()
            cfg[k] = v
        bad = [p["text"] for p in parse_phrases(cfg["phrases"]) if "{name}" not in p["text"]]
        if bad:
            raise ValueError("Every phrase needs {name}: " + bad[0])
        os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
        tmp = CONFIG_PATH + ".tmp"
        with open(tmp, "w") as f:
            json.dump({k: cfg[k] for k in DEFAULTS}, f, indent=2)
        os.replace(tmp, CONFIG_PATH)
        _cfg.update(cfg)
        _font_cache.clear()
        return cfg


def cfg():
    return _cfg or load_config()


def parse_phrases(text=None):
    out = []
    for line in (text if text is not None else cfg()["phrases"]).splitlines():
        if "|" not in line or line.strip().startswith("#"):
            continue
        cat, txt = (s.strip() for s in line.split("|", 1))
        if cat and txt:
            out.append({"id": len(out), "category": cat, "text": txt})
    return out


# ---------------------------------------------------------------- database

def db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with db() as con:
        con.execute("""CREATE TABLE IF NOT EXISTS bookings(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            slot TEXT NOT NULL,            -- 'YYYY-MM-DD HH:MM' local time
            status TEXT NOT NULL,          -- pending | approved | denied | cancelled
            shown INTEGER NOT NULL DEFAULT 0,
            ip TEXT,
            created TEXT NOT NULL)""")
        cols = {r["name"] for r in con.execute("PRAGMA table_info(bookings)")}
        for col, typ in (("message", "TEXT"), ("phrase", "TEXT"), ("category", "TEXT"), ("gift", "TEXT"), ("token", "TEXT")):
            if col not in cols:
                con.execute(f"ALTER TABLE bookings ADD COLUMN {col} {typ}")
        con.execute("CREATE INDEX IF NOT EXISTS ix_slot ON bookings(slot)")


# ---------------------------------------------------------------- schedule

def hm(s):
    hh, mm = s.split(":")
    return int(hh) * 60 + int(mm)


def mmss(s):
    parts = [int(p) for p in str(s).split(":")]
    return parts[0] * 60 + (parts[1] if len(parts) > 1 else 0)


def fmt12(minutes):
    return datetime(2000, 1, 1, minutes // 60, minutes % 60).strftime("%-I:%M %p")


def season_dates(c=None):
    c = c or cfg()
    today = date.today()
    start = today
    if c["season_start"]:
        try:
            start = max(today, date.fromisoformat(c["season_start"]))
        except ValueError:
            pass
    end = today + timedelta(days=int(c["days_ahead"]))
    if c["season_end"]:
        try:
            end = min(end, date.fromisoformat(c["season_end"]))
        except ValueError:
            pass
    out, d = [], start
    while d <= end:
        out.append(d)
        d += timedelta(days=1)
    return out


def show_starts(c=None):
    c = c or cfg()
    every = max(1, int(c["show_every_minutes"]))
    return list(range(hm(c["first_show"]), hm(c["last_show"]) + 1, every))


def shows(c=None):
    """Booking groups for one night: [(label, [slot start minutes...]), ...].

    "between": slots sit in the breaks - before the first show, between shows, after the last.
    "during":  slots sit inside each show.
    A slot is offered only if it starts at least `slot_tail_seconds` before its window closes.
    """
    c = c or cfg()
    length = mmss(c["show_length"])
    step = max(1, int(c["slot_minutes"]))
    tail = int(c["slot_tail_seconds"])
    starts = show_starts(c)
    out = []

    def fill(open_s, close_s):
        first = -(-open_s // 60)  # round up to the next whole minute
        return [m for m in range(first, close_s // 60 + 1, step) if m * 60 + tail <= close_s]

    mode = c.get("message_timing", "before_after")
    if mode == "during":
        for s in starts:
            out.append((f"{fmt12(s)} show", fill(s * 60, s * 60 + length)))
        return out
    if mode == "before_after":
        for s in starts:
            before = (s * 60 - tail) // 60            # latest whole minute that still finishes before the show
            after = -(-(s * 60 + length) // 60)       # first whole minute after the show ends
            out.append((f"{fmt12(s)} show", [(before, "before the show"), (after, "after the show")]))
        return out
    for i, s in enumerate(starts):
        if i == 0:
            pre = int(c["pre_show_minutes"])
            if pre > 0:
                out.append((f"Before the {fmt12(s)} show", fill((s - pre) * 60, s * 60)))
        else:
            prev_end = starts[i - 1] * 60 + length
            out.append((f"Before the {fmt12(s)} show", fill(prev_end, s * 60)))
    post = int(c["post_show_minutes"])
    if starts and post > 0:
        end = starts[-1] * 60 + length
        out.append(("After the last show", fill(end, end + post * 60)))
    return [g for g in out if g[1]]


def slot_dt(slot):
    return datetime.strptime(slot, "%Y-%m-%d %H:%M")


def counts_for(day):
    with db() as con:
        rows = con.execute("SELECT substr(slot,12,5) t, COUNT(*) n FROM bookings WHERE slot LIKE ? "
                           "AND status IN ('pending','approved') GROUP BY t", (day + " %",)).fetchall()
    return {r["t"]: r["n"] for r in rows}


def availability(day):
    """Shows for a night, each with its 2-minute slots and whether they can be booked."""
    c = cfg()
    used = counts_for(day)
    cutoff = datetime.now() + timedelta(minutes=int(c["min_lead_minutes"]))
    out = []
    for label, slots in shows(c):
        items = []
        for m in slots:
            note = ""
            if isinstance(m, tuple):
                m, note = m
            t = f"{m // 60:02d}:{m % 60:02d}"
            left = int(c["max_per_slot"]) - used.get(t, 0)
            passed = slot_dt(f"{day} {t}") < cutoff
            items.append({"time": t, "label": fmt12(m) + (f" – {note}" if note else ""), "left": max(0, left), "passed": passed,
                          "open": not passed and left > 0})
        out.append({"show": label, "slots": items})
    return out


def valid_slot(day, t):
    for s in availability(day):
        for x in s["slots"]:
            if x["time"] == t:
                return x
    return None


# ---------------------------------------------------------------- text checks

def _norm(text):
    t = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return t.translate(LEET)


def blocked(text):
    c = cfg()
    extra = [w.strip().lower() for w in re.split(r"[,\n]+", c.get("extra_blocked_words", "")) if w.strip()]
    base = _norm(text)
    words = re.findall(r"[a-z]+", base)
    squashed = "".join(words)
    dedup = re.sub(r"(.)\1+", r"\1", squashed)
    words_dedup = [re.sub(r"(.)\1+", r"\1", w) for w in words]
    for w in BLOCK_ANYWHERE + [x.replace(" ", "") for x in extra]:
        wd = re.sub(r"(.)\1+", r"\1", w)
        if w in squashed or (len(wd) >= 4 and wd in dedup):
            return True
    for w in BLOCK_WORD:
        if w in words or w in words_dedup:
            return True
    # Single letters spaced out ("f u c k") collapse into one token run.
    singles = "".join(w for w in words if len(w) == 1)
    if len(singles) >= 3 and any(w in singles for w in BLOCK_ANYWHERE + BLOCK_WORD if len(w) >= 3):
        return True
    return False


def tidy_case(s):
    if s.islower() or s.isupper():
        return " ".join(w[:1].upper() + w[1:].lower() for w in s.split(" "))
    return s


def clean_name(raw):
    c = cfg()
    name = re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(raw or "")).strip())
    if not name:
        return None, "Please type a name."
    if len(name) > int(c["max_name_length"]):
        return None, f"Names can be up to {c['max_name_length']} characters."
    if not NAME_RE.match(name):
        return None, "Please use letters only in the name (spaces, hyphens and apostrophes are OK)."
    if blocked(name):
        return None, "Sorry, we can't show that name. Please try another."
    return tidy_case(name), None


def clean_gift(raw):
    c = cfg()
    gift = re.sub(r"\s+", " ", unicodedata.normalize("NFC", str(raw or "")).strip().strip('"“”'))
    if not c["allow_gift"]:
        return "", None
    if not gift:
        return ("", None) if not c["require_gift"] else (None, "Please add a gift idea.")
    if len(gift) > int(c["max_gift_length"]):
        return None, f"Gift ideas can be up to {c['max_gift_length']} characters."
    if not GIFT_RE.match(gift):
        return None, "Please use letters and numbers only in the gift idea."
    if blocked(gift):
        return None, "Sorry, we can't show that gift idea. Please try another."
    low = gift.lower()
    if not re.match(r"^(a|an|the|some|my|more|lots|another|any|every|something|anything|\d+)\b", low) and not low.endswith("s"):
        gift = ("an " if low[0] in "aeiou" or low.startswith("xbox") else "a ") + gift
    return gift, None


def compose(name, phrase_text, gift=""):
    c = cfg()
    parts = [c["prefix"].strip(), phrase_text.replace("{name}", name)]
    if gift:
        parts.append(c["gift_template"].replace("{gift}", gift))
    parts.append(c["closing"].strip())
    return " ".join(p for p in parts if p)


def scroll_seconds(text, c=None):
    c = c or cfg()
    avg = int(c["font_size"]) * (0.72 if c.get("all_caps") else 0.62)
    return round((len(text) * avg + 50) / max(1, int(c["pixels_per_second"])))


# ---------------------------------------------------------------- bookings

_ip_hits = {}


def rate_ok(ip):
    now = time.time()
    hits = [t for t in _ip_hits.get(ip, []) if now - t < 3600]
    _ip_hits[ip] = hits
    return len(hits) < int(cfg()["per_ip_per_hour"])


def create_booking(data, ip):
    c = cfg()
    if not c["accept_bookings"]:
        return 403, {"ok": False, "error": "Bookings are closed right now."}
    if not rate_ok(ip):
        return 429, {"ok": False, "error": "That's a lot of requests! Please try again later."}
    name, err = clean_name(data.get("name"))
    if err:
        return 400, {"ok": False, "error": err}
    gift, err = clean_gift(data.get("gift"))
    if err:
        return 400, {"ok": False, "error": err}
    phrases = parse_phrases()
    try:
        phrase = phrases[int(data.get("phrase"))]
    except (TypeError, ValueError, IndexError):
        return 400, {"ok": False, "error": "Please pick a message."}
    day, t = str(data.get("date", "")), str(data.get("time", ""))
    if day not in {d.isoformat() for d in season_dates(c)}:
        return 400, {"ok": False, "error": "Please pick one of the listed nights."}
    message = compose(name, phrase["text"], gift)
    with lock:
        slot = valid_slot(day, t)
        if not slot:
            return 400, {"ok": False, "error": "Please pick one of the listed times."}
        if not slot["open"]:
            return 409, {"ok": False, "error": "Sorry, that time just filled up or has passed. Please pick another."}
        status = "pending" if c["approval_required"] else "approved"
        token = secrets.token_urlsafe(9)
        with db() as con:
            bid = con.execute(
                "INSERT INTO bookings(name,slot,status,ip,created,message,phrase,category,gift,token) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (name, f"{day} {t}", status, ip, datetime.now().isoformat(timespec="seconds"),
                 message, phrase["text"], phrase["category"], gift, token)).lastrowid
    _ip_hits.setdefault(ip, []).append(time.time())
    when = slot_dt(f"{day} {t}").strftime("%A, %B %-d at %-I:%M %p")
    log(f"booking #{bid} {name!r} {day} {t} {status} [{phrase['category']}] from {ip}")
    admin = c.get("admin_url", "").rstrip("/")
    notify({"event": "new_booking", "id": bid, "name": name, "date": day, "time": t, "when": when,
            "status": status, "category": phrase["category"], "gift": gift, "message": message,
            "admin_url": admin + "/" if admin else "",
            "approve_url": f"{admin}/q/{bid}/{token}/approve" if admin else "",
            "deny_url": f"{admin}/q/{bid}/{token}/deny" if admin else ""})
    return 200, {"ok": True, "id": bid, "name": name, "status": status, "when": when, "message": message}


def notify(payload):
    url = cfg().get("notify_url", "").strip()
    if not url:
        return

    def go():
        try:
            req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                         headers={"Content-Type": "application/json"})
            urllib.request.urlopen(req, timeout=10).read()
        except Exception as e:
            log("notify failed:", e)
    threading.Thread(target=go, daemon=True).start()


def list_bookings(day=None, include_past=False):
    q, args = "SELECT * FROM bookings", []
    if day:
        q += " WHERE slot LIKE ?"
        args.append(day + " %")
    elif not include_past:
        q += " WHERE slot >= ?"
        args.append((datetime.now() - timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"))
    q += " ORDER BY slot, id"
    with db() as con:
        rows = [dict(r) for r in con.execute(q, args).fetchall()]
    for r in rows:
        r.pop("token", None)
        r["message"] = r.get("message") or compose(r["name"], "Merry Christmas {name}!")
    return rows


STATUS_FOR = {"approve": "approved", "deny": "denied", "cancel": "cancelled"}


def set_status(bid, status, token=None):
    with db() as con:
        if token is not None:
            row = con.execute("SELECT token FROM bookings WHERE id=?", (bid,)).fetchone()
            if not row or not row["token"] or not secrets.compare_digest(row["token"], token):
                return False
        return con.execute("UPDATE bookings SET status=? WHERE id=?", (status, bid)).rowcount > 0


def get_booking(bid):
    with db() as con:
        r = con.execute("SELECT * FROM bookings WHERE id=?", (bid,)).fetchone()
    return dict(r) if r else None


def delete_booking(bid):
    with db() as con:
        return con.execute("DELETE FROM bookings WHERE id=?", (bid,)).rowcount > 0


# ---------------------------------------------------------------- FPP overlay

def fpp(method, path, body=None, timeout=5):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(FPP_API + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"} if data else {})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        txt = r.read().decode(errors="replace")
    try:
        return json.loads(txt)
    except ValueError:
        return txt


def show_text(text):
    """Scroll text once on the configured model and block until it finishes."""
    c = cfg()
    if c.get("all_caps"):
        text = text.upper()
    base = "/api/overlays/model/" + quote(c["model"], safe="")
    fpp("PUT", base + "/state", {"State": int(c["overlay_state"])})
    fpp("PUT", base + "/text", {
        "Message": text, "Color": c["color"], "Font": c["font"], "FontSize": int(c["font_size"]),
        "AntiAlias": bool(c["antialias"]), "Position": "R2L",
        "PixelsPerSecond": int(c["pixels_per_second"]), "AutoEnable": False,
    })
    t0 = time.time()
    time.sleep(1.0)
    try:
        while time.time() - t0 < 180:
            st = fpp("GET", base)
            if not isinstance(st, dict) or not st.get("effectRunning"):
                break
            time.sleep(0.5)
    finally:
        try:
            fpp("GET", base + "/clear")
        finally:
            fpp("PUT", base + "/state", {"State": 0})
    return round(time.time() - t0, 1)


display_lock = threading.Lock()
status_info = {"last_shown": None, "last_error": None, "now_showing": None,
               "started": datetime.now().isoformat(timespec="seconds")}


def display(text):
    with display_lock:
        status_info["now_showing"] = text
        try:
            secs = show_text(text)
            status_info["last_shown"] = {"text": text, "at": datetime.now().isoformat(timespec="seconds"), "seconds": secs}
            status_info["last_error"] = None
            return True, secs
        except Exception as e:
            status_info["last_error"] = f"{datetime.now():%H:%M:%S} {e}"
            log("display error:", e)
            return False, str(e)
        finally:
            status_info["now_showing"] = None


def due_bookings(now=None):
    """Approved bookings whose slot is running and that are owed another showing."""
    c = cfg()
    now = now or datetime.now()
    step = max(1, int(c["slot_minutes"]))
    reps = max(1, int(c["repeats_per_slot"]))
    grace = 3  # minutes: a message that never got shown (queue ran long) is still shown, late
    lo = (now - timedelta(minutes=step + grace)).strftime("%Y-%m-%d %H:%M")
    hi = now.strftime("%Y-%m-%d %H:%M")
    with db() as con:
        rows = [dict(r) for r in con.execute(
            "SELECT * FROM bookings WHERE status='approved' AND slot > ? AND slot <= ? ORDER BY shown, slot, id",
            (lo, hi)).fetchall()]
    out = []
    for b in rows:
        elapsed = (now - slot_dt(b["slot"])).total_seconds()
        if elapsed < 0:
            continue
        if elapsed >= step * 60:
            if b["shown"] == 0 and elapsed < (step + grace) * 60:
                out.append(b)
            continue
        owed = min(reps, int(elapsed // (step * 60 / reps)) + 1)
        if b["shown"] < owed:
            out.append(b)
    return out


def scheduler():
    log("scheduler started")
    while True:
        try:
            if cfg()["display_enabled"]:
                due = due_bookings()
                if due:
                    b = due[0]
                    msg = b.get("message") or compose(b["name"], "Merry Christmas {name}!")
                    ok, info = display(msg)
                    if not ok:
                        # FPP is off or unreachable: leave the booking owed and try again shortly.
                        time.sleep(15)
                        continue
                    with db() as con:
                        con.execute("UPDATE bookings SET shown=shown+1 WHERE id=?", (b["id"],))
                    log(f"showed #{b['id']} {b['name']!r} ok={ok} {info}")
                    continue
        except Exception as e:
            log("scheduler error:", e)
        time.sleep(2)


# ---------------------------------------------------------------- font file (so the booking page preview uses FPP's real font)

_font_cache = {}


def font_file(name):
    """Find the font file FPP uses for `name`: a file whose name matches, else fontconfig's best match."""
    if name in _font_cache:
        return _font_cache[name]
    want = re.sub(r"[^a-z0-9]", "", name.lower())
    path = None
    roots = [d for d in os.environ.get("FONT_DIRS", "").split(":") if d]
    for root in roots + ["/usr/share/fonts", "/usr/local/share/fonts", os.path.join(MEDIA, "fonts")]:
        for dp, _, files in os.walk(root):
            for fn in files:
                stem, ext = os.path.splitext(fn)
                if ext.lower() in (".ttf", ".otf") and re.sub(r"[^a-z0-9]", "", stem.lower()) == want:
                    path = os.path.join(dp, fn)
                    break
            if path:
                break
        if path:
            break
    if not path:
        try:
            import subprocess
            out = subprocess.run(["fc-match", "-f", "%{file}", name], capture_output=True, text=True, timeout=5).stdout.strip()
            if out.lower().endswith((".ttf", ".otf")) and os.path.isfile(out):
                path = out
        except Exception:
            pass
    _font_cache[name] = path
    return path


# ---------------------------------------------------------------- HTTP

def read_file(name):
    with open(os.path.join(HERE, "www", name), "rb") as f:
        return f.read()


class Base(BaseHTTPRequestHandler):
    server_version = "ShowGreetings/2.0"

    def log_message(self, fmt, *args):
        pass

    def client_ip(self):
        for hdr in ("CF-Connecting-IP", "X-Forwarded-For"):
            v = self.headers.get(hdr)
            if v:
                return v.split(",")[0].strip()
        return self.client_address[0]

    def send(self, code, body, ctype="application/json; charset=utf-8", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 20000:
            return {}
        raw = self.rfile.read(n) if n else b""
        if "json" in self.headers.get("Content-Type", ""):
            try:
                return json.loads(raw or b"{}")
            except ValueError:
                return {}
        return {k: v[0] for k, v in parse_qs(raw.decode(errors="replace")).items()}


class PublicHandler(Base):
    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path in ("/", "/index.html"):
            return self.send(200, read_file("index.html"), "text/html; charset=utf-8", {
                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
                                           "font-src 'self' https://fonts.gstatic.com; script-src 'self' 'unsafe-inline'; img-src 'self' data:"})
        if u.path == "/api/info":
            c = cfg()
            nights = [{"date": d.isoformat(), "label": d.strftime("%a, %b %-d")} for d in season_dates(c)]
            day = q.get("date") or (nights[0]["date"] if nights else "")
            return self.send(200, {
                "title": c["show_title"], "display_name": c["display_name"], "accepting": bool(c["accept_bookings"]),
                "approval": bool(c["approval_required"]), "prefix": c["prefix"],
                "phrases": parse_phrases(), "all_caps": bool(c["all_caps"]),
                "font": c["font"], "font_size": int(c["font_size"]), "color": c["color"],
                "allow_gift": bool(c["allow_gift"]), "require_gift": bool(c["require_gift"]) and bool(c["allow_gift"]),
                "closing": c["closing"],
                "gift_template": c["gift_template"], "max_gift_length": int(c["max_gift_length"]),
                "max_name_length": int(c["max_name_length"]), "slot_minutes": int(c["slot_minutes"]),
                "nights": nights, "date": day, "shows": availability(day) if day else [],
            })
        if u.path == "/api/font":
            path = font_file(cfg()["font"])
            if not path:
                return self.send(404, {"ok": False})
            with open(path, "rb") as f:
                data = f.read()
            ctype = "font/otf" if path.lower().endswith(".otf") else "font/ttf"
            return self.send(200, data, ctype, {"Cache-Control": "public, max-age=3600"})
        if u.path == "/healthz":
            return self.send(200, {"ok": True})
        self.send(404, {"ok": False, "error": "Not found"})

    do_HEAD = do_GET

    def do_POST(self):
        if urlparse(self.path).path == "/api/book":
            code, body = create_booking(self.body_json(), self.client_ip())
            return self.send(code, body)
        self.send(404, {"ok": False, "error": "Not found"})


QUICK_PAGE = """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title}</title>
<style>body{{font:18px/1.5 system-ui,sans-serif;margin:0;padding:32px 20px;background:#f6f7f9;color:#17212b;text-align:center}}
.c{{max-width:460px;margin:0 auto;background:#fff;border:1px solid #dde3e9;border-radius:14px;padding:24px}}
h1{{font-size:26px;margin:0 0 10px;color:{color}}}p{{margin:0 0 12px}}a{{color:#2563c9}}</style></head>
<body><div class="c"><h1>{title}</h1><p><b>{name}</b> &middot; {when}</p><p>&ldquo;{message}&rdquo;</p>
<p><a href="/">Open all bookings</a></p></div></body></html>"""


class AdminHandler(Base):
    def cors(self):
        return {"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
                "Access-Control-Allow-Headers": "Content-Type"}

    def do_OPTIONS(self):
        self.send(204, b"", "text/plain", self.cors())

    def quick(self, bid, token, action):
        if action not in ("approve", "deny") or not set_status(bid, STATUS_FOR[action], token):
            return self.send(404, QUICK_PAGE.format(title="Link not valid", color="#c62832", name="", when="",
                                                    message="This booking may have been deleted."), "text/html; charset=utf-8")
        b = get_booking(bid)
        when = slot_dt(b["slot"]).strftime("%a %b %-d, %-I:%M %p")
        title, color = ("Approved", "#1f8a55") if action == "approve" else ("Denied", "#c62832")
        log(f"#{bid} {title.lower()} from phone link")
        return self.send(200, QUICK_PAGE.format(title=title, color=color, name=h(b["name"]), when=h(when),
                                                message=h(b.get("message") or "")), "text/html; charset=utf-8")

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        parts = u.path.strip("/").split("/")
        if u.path in ("/", "/index.html"):
            return self.send(200, read_file("admin.html"), "text/html; charset=utf-8")
        if len(parts) == 4 and parts[0] == "q" and parts[1].isdigit():
            return self.quick(int(parts[1]), parts[2], parts[3])
        if u.path == "/api/settings":
            return self.send(200, cfg(), extra=self.cors())
        if u.path == "/api/bookings":
            return self.send(200, list_bookings(q.get("date"), q.get("past") == "1"), extra=self.cors())
        if u.path == "/api/status":
            c = cfg()
            longest = max((compose("Christopher", p["text"], "a remote control monster truck") for p in parse_phrases()), key=len, default="")
            return self.send(200, dict(status_info, now=datetime.now().isoformat(timespec="seconds"),
                                       due=[b["name"] for b in due_bookings()],
                                       longest_seconds=scroll_seconds(longest, c)), extra=self.cors())
        if u.path == "/api/slots":
            return self.send(200, [{"show": label, "slots": [{"label": fmt12(m[0] if isinstance(m, tuple) else m)} for m in slots]}
                                   for label, slots in shows()], extra=self.cors())
        if u.path in ("/api/models", "/api/fonts"):
            try:
                data = fpp("GET", "/api/overlays/models" if u.path == "/api/models" else "/api/overlays/fonts")
                if u.path == "/api/models":
                    data = sorted(m.get("Name", "") for m in data)
                return self.send(200, data, extra=self.cors())
            except Exception as e:
                return self.send(502, {"ok": False, "error": str(e)}, extra=self.cors())
        self.send(404, {"ok": False}, extra=self.cors())

    def do_POST(self):
        u = urlparse(self.path)
        data = self.body_json()
        parts = u.path.strip("/").split("/")
        if u.path == "/api/settings":
            try:
                return self.send(200, save_config(data), extra=self.cors())
            except Exception as e:
                return self.send(400, {"ok": False, "error": str(e)}, extra=self.cors())
        if u.path == "/api/test":
            name, err = clean_name(data.get("name") or "Johnny")
            gift, gerr = clean_gift(data.get("gift") or "a toy truck")
            if err or gerr:
                return self.send(400, {"ok": False, "error": err or gerr}, extra=self.cors())
            phrases = parse_phrases()
            try:
                ptxt = phrases[int(data.get("phrase", 0))]["text"]
            except (ValueError, IndexError):
                ptxt = "Merry Christmas {name}!"
            msg = compose(name, ptxt, gift)
            if display_lock.locked():
                return self.send(409, {"ok": False, "error": "Something is showing right now; try again shortly."}, extra=self.cors())
            threading.Thread(target=display, args=(msg,), daemon=True).start()
            shown = msg.upper() if cfg().get("all_caps") else msg
            return self.send(200, {"ok": True, "message": shown, "seconds": scroll_seconds(shown)}, extra=self.cors())
        if u.path == "/api/check":
            name, err = clean_name(data.get("name"))
            return self.send(200, {"ok": not err, "name": name, "error": err}, extra=self.cors())
        if u.path == "/api/book":
            # Owner booking from the LAN: skips rate limit, approval and the slot grid.
            name, err = clean_name(data.get("name"))
            gift, gerr = clean_gift(data.get("gift"))
            if err or gerr:
                return self.send(400, {"ok": False, "error": err or gerr}, extra=self.cors())
            phrases = parse_phrases()
            try:
                p = phrases[int(data.get("phrase", 0))]
            except (ValueError, IndexError):
                p = {"text": "Merry Christmas {name}!", "category": "Owner"}
            slot = f"{data.get('date')} {data.get('time')}"
            try:
                slot_dt(slot)
            except ValueError:
                return self.send(400, {"ok": False, "error": "Bad date/time"}, extra=self.cors())
            with db() as con:
                bid = con.execute(
                    "INSERT INTO bookings(name,slot,status,ip,created,message,phrase,category,gift,token) VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (name, slot, "approved", "admin", datetime.now().isoformat(timespec="seconds"),
                     compose(name, p["text"], gift), p["text"], p["category"], gift, secrets.token_urlsafe(9))).lastrowid
            return self.send(200, {"ok": True, "id": bid}, extra=self.cors())
        if len(parts) == 4 and parts[:2] == ["api", "bookings"] and parts[2].isdigit():
            bid, action = int(parts[2]), parts[3]
            ok = False
            if action in STATUS_FOR:
                ok = set_status(bid, STATUS_FOR[action])
            elif action == "delete":
                ok = delete_booking(bid)
            return self.send(200 if ok else 404, {"ok": ok}, extra=self.cors())
        self.send(404, {"ok": False}, extra=self.cors())


def serve(handler, port, host="0.0.0.0"):
    srv = ThreadingHTTPServer((host, port), handler)
    srv.daemon_threads = True
    log(f"{handler.__name__} listening on {host}:{port}")
    srv.serve_forever()


def main():
    c = load_config()
    init_db()
    threading.Thread(target=scheduler, daemon=True).start()
    threading.Thread(target=serve, args=(AdminHandler, int(c["admin_port"])), daemon=True).start()
    serve(PublicHandler, int(c["public_port"]))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
