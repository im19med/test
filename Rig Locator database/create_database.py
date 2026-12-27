"""Create rig_locator.db from schema.sql and the Rig Locator's built-in lists.

Run:  python create_database.py
Needs only Python 3.9 or newer. It never replaces an existing database.
"""
import datetime
import json
import re
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DB = HERE / "rig_locator.db"
DATA_JS = HERE.parent / "Rig Locator web files" / "data.js"

ROUTE_POINTS = [(1, "Duqm", 19.638792757836903, 57.69199451021117),
                (2, "Haima", 19.956462655059063, 56.27696339512893)]


def read_lists():
    """data.js has one line per list: const NAME = <JSON>;"""
    found = re.findall(r"^const (\w+) = (.*);\s*$", DATA_JS.read_text(encoding="utf-8"), re.M)
    return {name: json.loads(value) for name, value in found}


def fill(con, lists):
    wells, contacts = lists["BUILTIN_WELLS"], lists["BUILTIN_CONTACTS"]
    con.executemany(
        "INSERT INTO wells(well_id, lat, lon, status, planned_date, field, rig) VALUES (?,?,?,?,?,?,?)",
        [(well_id, *w) for well_id, w in wells.items()])
    for key, (name, pe, phones, other) in contacts.items():
        con.execute("INSERT INTO rigs(rig_key, name) VALUES (?,?)", (key, name))
        for kind, values in (("pe", pe), ("phone", phones), ("other", other)):
            con.executemany("INSERT INTO rig_contacts(rig_key, kind, value) VALUES (?,?,?)",
                            [(key, kind, v) for v in values])
    con.executemany("INSERT INTO sources(kind, text) VALUES (?,?)",
                    [("wells", lists["BUILTIN_SRC"]), ("contacts", lists["BUILTIN_CON_SRC"])])
    con.executemany("INSERT INTO route_points VALUES (?,?,?,?)", ROUTE_POINTS)
    con.execute("INSERT INTO change_log(at, action) VALUES (?,?)",
                (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                 f"Database created: {len(wells)} wells, {len(contacts)} rigs"))
    return len(wells), len(contacts)


def main():
    if DB.exists():
        sys.exit(f"{DB.name} already exists, so nothing was changed. Move it away first to make a new one.")
    lists = read_lists()
    schema = (HERE / "schema.sql").read_text(encoding="utf-8")
    con = sqlite3.connect(DB)
    try:
        con.execute("PRAGMA foreign_keys=ON")
        con.executescript(schema)
        with con:
            wells, rigs = fill(con, lists)
    except Exception:
        con.close()
        DB.unlink()  # do not leave a half-made database behind
        raise
    con.close()
    print(f"Created {DB.name}: {wells} wells, {rigs} rigs")


if __name__ == "__main__":
    main()
