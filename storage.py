"""Moves the Rig Locator's saved data between the page and the database tables.

Each list the page saves has a load function (tables -> the page's format)
and a save function (the page's format -> tables).
"""
import datetime
import json

import create_database as base


class Conflict(Exception):
    """The list was changed somewhere else after this page loaded it."""


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def log(con, action):
    con.execute("INSERT INTO change_log(at, action) VALUES (?,?)", (now(), action))


def setting(con, key):
    row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row[0] if row else ""


def set_setting(con, key, value):
    con.execute("INSERT OR REPLACE INTO settings(key, value) VALUES (?,?)", (key, value))


def source(con, kind):
    row = con.execute("SELECT text FROM sources WHERE kind=?", (kind,)).fetchone()
    return row[0] if row else ""


def items(con, table, key_column, kinds):
    """{key: {kind: [values]}} in the order they were added."""
    out = {}
    for key, kind, value in con.execute(f"SELECT {key_column}, kind, value FROM {table} ORDER BY rowid"):
        out.setdefault(key, {k: [] for k in kinds})[kind].append(value)
    return out


def put_items(con, table, key_column, key, groups):
    for kind, values in groups.items():
        con.executemany(f"INSERT OR IGNORE INTO {table}({key_column}, kind, value) VALUES (?,?,?)",
                        [(key, kind, str(v)) for v in values])


# ---------- well list and rig contacts ----------
# "own" = a list the user loaded. Without one, the page uses the built-in list from data.js.
def load_wells(con):
    if setting(con, "own_wells") != "1":
        return None
    wells = {r[0]: list(r[1:]) for r in con.execute(
        "SELECT well_id, lat, lon, status, planned_date, field, rig FROM wells ORDER BY rowid")}
    blank = [r[0] for r in con.execute("SELECT well_id FROM wells_without_coordinates ORDER BY rowid")]
    return {"wells": wells, "src": source(con, "wells"), "blank": blank}


def save_wells(con, value):
    con.execute("DELETE FROM wells_without_coordinates")
    if value is None:
        lists = base.read_lists()
        base.put_wells(con, lists["BUILTIN_WELLS"], lists["BUILTIN_SRC"])
    else:
        base.put_wells(con, value["wells"], value["src"])
        con.executemany("INSERT OR IGNORE INTO wells_without_coordinates VALUES (?)",
                        [(w,) for w in value.get("blank") or []])
    set_setting(con, "own_wells", "0" if value is None else "1")
    log(con, "Well list: " + source(con, "wells"))


def load_contacts(con):
    if setting(con, "own_contacts") != "1":
        return None
    out = {key: [name, [], [], []] for key, name in con.execute("SELECT rig_key, name FROM rigs ORDER BY rowid")}
    place = {"pe": 1, "phone": 2, "other": 3}
    for key, kind, value in con.execute("SELECT rig_key, kind, value FROM rig_contacts ORDER BY id"):
        out[key][place[kind]].append(value)
    return {"c": out, "src": source(con, "contacts")}


def save_contacts(con, value):
    if value is None:
        lists = base.read_lists()
        base.put_contacts(con, lists["BUILTIN_CONTACTS"], lists["BUILTIN_CON_SRC"])
    else:
        base.put_contacts(con, value["c"], value["src"])
    set_setting(con, "own_contacts", "0" if value is None else "1")
    log(con, "Rig contacts: " + source(con, "contacts"))


def refresh_built_in(con):
    """When data.js holds a newer built-in list, use it, unless the user loaded their own."""
    lists = base.read_lists()
    if setting(con, "own_wells") != "1" and source(con, "wells") != lists["BUILTIN_SRC"]:
        save_wells(con, None)
    if setting(con, "own_contacts") != "1" and source(con, "contacts") != lists["BUILTIN_CON_SRC"]:
        save_contacts(con, None)


# ---------- locations typed in by hand ----------
def load_places(con):
    return {key: {"name": name, "lat": lat, "lon": lon} for key, name, lat, lon in con.execute(
        "SELECT place_key, name, lat, lon FROM places ORDER BY rowid")}


def save_places(con, value):
    con.execute("DELETE FROM places")
    con.executemany("INSERT INTO places(place_key, name, lat, lon) VALUES (?,?,?,?)",
                    [(k, p["name"], p["lat"], p["lon"]) for k, p in (value or {}).items()])


# ---------- destination memory ----------
DESTINATION_KINDS = ("other_name", "unloading_point", "load_no")


def load_destinations(con):
    lists = items(con, "destination_items", "place_key", DESTINATION_KINDS)
    out = {}
    for key, name, lat, lon, src, km, first, last, t in con.execute(
            "SELECT place_key, name, lat, lon, location_from, haima_km, first_used, last_used, confirmed_at"
            " FROM destinations ORDER BY rowid"):
        mine = lists.get(key, {})
        out[key] = {"name": name, "names": mine.get("other_name", []), "ups": mine.get("unloading_point", []),
                    "lat": lat, "lon": lon, "src": src, "km": km, "loads": mine.get("load_no", []),
                    "first": first, "last": last, "t": t}
    return out


def save_destinations(con, value):
    con.execute("DELETE FROM destination_items")
    con.execute("DELETE FROM destinations")
    for key, m in (value or {}).items():
        con.execute("INSERT INTO destinations(place_key, name, lat, lon, location_from, haima_km,"
                    " first_used, last_used, confirmed_at) VALUES (?,?,?,?,?,?,?,?,?)",
                    (key, m["name"], m["lat"], m["lon"], m["src"], m["km"], m["first"], m["last"], m["t"]))
        put_items(con, "destination_items", "place_key", key,
                  dict(zip(DESTINATION_KINDS, (m["names"], m["ups"], m["loads"]))))


# ---------- wells with no location ----------
MISSING_KINDS = ("other_name", "unloading_point", "load_no", "source")


def load_missing(con):
    lists = items(con, "missing_well_items", "well_id", MISSING_KINDS)
    out = {}
    for r in con.execute("SELECT * FROM missing_wells ORDER BY rowid"):
        mine = lists.get(r["well_id"], {})
        out[r["well_id"]] = {
            "id": r["well_id"], "name": r["name"], "names": mine.get("other_name", []),
            "ups": mine.get("unloading_point", []), "loads": mine.get("load_no", []), "srcs": mine.get("source", []),
            "first": r["first_used"], "last": r["last_used"], "logged": r["logged_on"],
            "cause": r["cause"], "note": r["note"], "status": r["status"], "fixed": r["fixed_on"],
            "how": r["fixed_how"], "t": r["updated_at"], "inList": bool(r["in_list"]), "miss": r["missed_checks"]}
    return out


def save_missing(con, value):
    con.execute("DELETE FROM missing_well_items")
    con.execute("DELETE FROM missing_wells")
    for key, m in (value or {}).items():
        con.execute("INSERT INTO missing_wells(well_id, name, status, cause, note, first_used, last_used, logged_on,"
                    " fixed_on, fixed_how, in_list, missed_checks, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (key, m["name"], m["status"], m["cause"], m["note"], m["first"], m["last"], m["logged"],
                     m["fixed"], m["how"], int(bool(m.get("inList"))), m.get("miss") or 0, m["t"]))
        put_items(con, "missing_well_items", "well_id", key,
                  dict(zip(MISSING_KINDS, (m["names"], m["ups"], m["loads"], m["srcs"]))))


# ---------- weekly well list checks (newest first) ----------
CHECK_RESULTS = {"found": "found", "still_missing": "still", "lost": "lost"}


def load_checks(con):
    out = {at: {"at": at, "src": src, "wells": n, "found": [], "still": [], "lost": []} for at, src, n in con.execute(
        "SELECT checked_at, source, wells_in_list FROM well_checks ORDER BY checked_at DESC")}
    for at, result, well in con.execute("SELECT checked_at, result, well_id FROM well_check_items ORDER BY rowid"):
        out[at][CHECK_RESULTS[result]].append(well)
    return list(out.values())


def save_checks(con, value):
    con.execute("DELETE FROM well_check_items")
    con.execute("DELETE FROM well_checks")
    for c in value or []:
        con.execute("INSERT OR IGNORE INTO well_checks VALUES (?,?,?)", (c["at"], c["src"], c["wells"]))
        for result, field in CHECK_RESULTS.items():
            con.executemany("INSERT OR IGNORE INTO well_check_items VALUES (?,?,?)",
                            [(c["at"], result, w) for w in c[field]])


LISTS = {
    "wells": (load_wells, save_wells),
    "contacts": (load_contacts, save_contacts),
    "places": (load_places, save_places),
    "destinations": (load_destinations, save_destinations),
    "missing": (load_missing, save_missing),
    "checks": (load_checks, save_checks),
}


def version(con, name):
    row = con.execute("SELECT version FROM saved_versions WHERE name=?", (name,)).fetchone()
    return row[0] if row else 0


def load_all(con):
    return {name: {"version": version(con, name), "value": load(con)} for name, (load, _) in LISTS.items()}


def save(con, name, value, seen_version):
    """Save one list and return its new version. Run inside a transaction."""
    load, store = LISTS[name]
    current, before = version(con, name), load(con)
    store(con, value)
    if load(con) == before:
        return current
    if seen_version != current:
        raise Conflict
    con.execute("INSERT OR REPLACE INTO saved_versions VALUES (?,?)", (name, current + 1))
    return current + 1


# ---------- daily loading lists ----------
TRUCK = ("sl", "veh", "load", "date", "lp", "up", "dest")            # what the loading list says
FOUND = ("wid", "kind", "lat", "lon", "status", "field", "contact")  # what the Rig Locator found that day


def save_loading_list(con, name, list_date, rows):
    """Keep a loading list. The same list loaded again updates the first copy."""
    trucks = [tuple(str(r.get(c) or "") for c in TRUCK) for r in rows]
    list_id = None
    for (old,) in con.execute("SELECT id FROM loading_lists WHERE list_date=?", (list_date,)).fetchall():
        if [tuple(r) for r in con.execute(f"SELECT {','.join(TRUCK)} FROM loads WHERE list_id=? ORDER BY id", (old,))] == trucks:
            list_id = old
    if list_id is None:
        list_id = con.execute("INSERT INTO loading_lists(name, list_date, saved_at) VALUES (?,?,?)",
                              (name, list_date, now())).lastrowid
        log(con, f"Loading list saved: {name}, {len(rows)} trucks")
    con.execute("DELETE FROM loads WHERE list_id=?", (list_id,))
    columns = TRUCK + FOUND
    con.executemany(f"INSERT INTO loads(list_id,{','.join(columns)}) VALUES (?{',?' * len(columns)})",
                    [(list_id, *t, *(r.get(c) for c in FOUND)) for t, r in zip(trucks, rows)])
    return list_id


def loading_lists(con):
    return [dict(r) for r in con.execute(
        "SELECT l.id, l.name, l.list_date, l.saved_at, COUNT(t.id) AS trucks, COALESCE(SUM(t.kind='miss'),0) AS missing"
        " FROM loading_lists l LEFT JOIN loads t ON t.list_id=l.id GROUP BY l.id ORDER BY l.list_date DESC, l.id DESC")]


def loading_list(con, list_id):
    row = con.execute("SELECT id, name, list_date FROM loading_lists WHERE id=?", (list_id,)).fetchone()
    if not row:
        return None
    rows = con.execute(f"SELECT {','.join(TRUCK)} FROM loads WHERE list_id=? ORDER BY id", (list_id,))
    return {**dict(row), "rows": [dict(r) for r in rows]}


def delete_loading_list(con, list_id):
    row = con.execute("SELECT name, list_date FROM loading_lists WHERE id=?", (list_id,)).fetchone()
    if row:
        con.execute("DELETE FROM loading_lists WHERE id=?", (list_id,))
        log(con, f"Loading list removed: {row['name']}, {row['list_date']}")
