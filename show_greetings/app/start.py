#!/usr/bin/env python3
"""Home Assistant add-on entry point for Show Greetings.

Runs the booking page (8899) and admin page (8900) on Home Assistant so they stay
up when the FPP is powered off. Messages are sent to FPP's overlay API over the
network whenever FPP is on.

The first time FPP can be reached, this copies the plugin's settings and bookings
from the FPP and turns off the copy running on the FPP, so nothing shows twice.
"""
import json
import os
import sqlite3
import threading
import time
import urllib.request

DATA = os.environ.get("ADDON_DATA", "/data")
OPTIONS = os.path.join(DATA, "options.json")
CONFIG = os.path.join(DATA, "config.json")
DBFILE = os.path.join(DATA, "bookings.db")
MARK = os.path.join(DATA, "migrated_from_fpp")

try:
    opts = json.load(open(OPTIONS))
except Exception:
    opts = {}
FPP_HOST = (opts.get("fpp_host") or "fpp.local").strip()
IMPORT = opts.get("import_from_fpp_plugin", True)
ADMIN_URL = (opts.get("admin_url") or "").strip().rstrip("/")
FPP = "http://" + FPP_HOST
OLD_ADMIN = f"http://{FPP_HOST}:8900"

os.environ["FPP_API"] = FPP
os.environ["GREETINGS_CONFIG"] = CONFIG
os.environ["GREETINGS_DB"] = DBFILE
os.environ["FPP_MEDIA"] = os.path.join(DATA, "media")
os.environ["FONT_DIRS"] = os.path.join(DATA, "fonts") + ":/share/show_greetings/fonts"

import greetingsd as g  # noqa: E402  (reads the environment above)


def get(url, timeout=5):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode(errors="replace"))


def post(url, body, timeout=5):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def fix_admin_url():
    if ADMIN_URL and g.cfg().get("admin_url") != ADMIN_URL:
        g.save_config({"admin_url": ADMIN_URL})
        g.log("admin address set to", ADMIN_URL)


PLUGIN_API = FPP + "/api/plugin/fpp-plugin-greetings/sg"
# Where the copy on the FPP keeps its control API: plugin 1.0 (through FPP's own web server), then 0.x (port 8900).
SOURCES = [
    (PLUGIN_API + "/settings", PLUGIN_API + "/bookings?past=1", PLUGIN_API + "/settings"),
    (OLD_ADMIN + "/api/settings", OLD_ADMIN + "/api/bookings?past=1", OLD_ADMIN + "/api/settings"),
]
QUIET = {"display_enabled": False, "accept_bookings": False, "public_enabled": False}


def find_source():
    for s_url, b_url, p_url in SOURCES:
        try:
            d = get(s_url)
            if isinstance(d, dict) and "phrases" in d:
                return d, b_url, p_url
        except Exception:
            pass
    return None, None, None


def migrate_once():
    """Return True when finished (or nothing to do)."""
    old, b_url, p_url = find_source()
    if old is None:
        return False
    # 1. Settings (only if none have been saved here yet).
    if not os.path.exists(CONFIG):
        keep = {k: v for k, v in old.items() if k in g.DEFAULTS and k not in ("admin_url", "public_port", "admin_port")}
        keep["display_enabled"] = True
        keep["accept_bookings"] = True
        g.save_config(keep)
        g.log(f"copied {len(keep)} settings from the FPP")
    fix_admin_url()

    # 2. Bookings.
    try:
        rows = get(b_url, timeout=10)
    except Exception as e:
        g.log("could not read bookings from the FPP:", e)
        return False
    added = 0
    with g.db() as con:
        have = {r[0] for r in con.execute("SELECT id FROM bookings")}
        for b in rows if isinstance(rows, list) else []:
            if b.get("id") in have:
                continue
            con.execute(
                "INSERT INTO bookings(id,name,slot,status,shown,ip,created,message,phrase,category,gift,token)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (b.get("id"), b.get("name", ""), b.get("slot", ""), b.get("status", "pending"), int(b.get("shown") or 0),
                 b.get("ip"), b.get("created") or time.strftime("%Y-%m-%dT%H:%M:%S"), b.get("message"),
                 b.get("phrase"), b.get("category"), b.get("gift"), g.secrets.token_urlsafe(9)))
            added += 1
    g.log(f"copied {added} bookings from the FPP")

    # 3. Turn off the copy on the FPP (its booking page and its display) so nothing is shown twice.
    try:
        post(p_url, QUIET, timeout=10)
        g.log("turned off the booking page and display of the copy on the FPP")
    except Exception as e:
        g.log("could not turn off the copy on the FPP:", e)
        return False
    open(MARK, "w").write(time.strftime("%Y-%m-%d %H:%M:%S") + "\n")
    return True


def migrator():
    if not IMPORT:
        return
    while not os.path.exists(MARK):
        try:
            if migrate_once():
                break
        except Exception as e:
            g.log("migration error:", e)
        time.sleep(60)


def main():
    os.makedirs(os.path.join(DATA, "fonts"), exist_ok=True)
    g.load_config()
    g.init_db()
    if os.path.exists(CONFIG):
        fix_admin_url()
    g.log(f"Show Greetings on Home Assistant; FPP at {FPP}")
    threading.Thread(target=migrator, daemon=True).start()
    g.main()


if __name__ == "__main__":
    main()
