-- Rig Locator database (SQLite). create_database.py runs this file.
-- Dates are text: YYYY-MM-DD. Yes/no values are 1/0.
CREATE TABLE IF NOT EXISTS wells (
  well_id TEXT PRIMARY KEY,
  lat REAL NOT NULL CHECK (lat BETWEEN 16 AND 27),
  lon REAL NOT NULL CHECK (lon BETWEEN 51 AND 60.5),
  status TEXT NOT NULL DEFAULT '',      -- Final / Preliminary
  planned_date TEXT NOT NULL DEFAULT '',
  field TEXT NOT NULL DEFAULT '',
  rig TEXT NOT NULL DEFAULT '',
  manual INTEGER NOT NULL DEFAULT 0     -- 1 = typed in the app, kept when a file is imported
);
CREATE TABLE IF NOT EXISTS rigs (
  rig_key TEXT PRIMARY KEY,             -- RIG129 for Rig 129, RIG-129 and SWER-129
  name TEXT NOT NULL,
  manual INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS rig_contacts (
  id INTEGER PRIMARY KEY,
  rig_key TEXT NOT NULL REFERENCES rigs(rig_key) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('pe','phone','other')),
  value TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS contacts_by_rig ON rig_contacts(rig_key);
CREATE TABLE IF NOT EXISTS sources (    -- which file each list came from
  kind TEXT PRIMARY KEY, text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS loading_lists (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL,
  list_date TEXT NOT NULL,              -- YYYY-MM-DD
  saved_at TEXT NOT NULL, notes TEXT NOT NULL DEFAULT '[]'
);
-- Each load keeps the location and contacts used that day,
-- so history stays correct when a well or contact changes later.
CREATE TABLE IF NOT EXISTS loads (
  id INTEGER PRIMARY KEY,
  list_id INTEGER NOT NULL REFERENCES loading_lists(id) ON DELETE CASCADE,
  sl TEXT, veh TEXT, load TEXT, date TEXT, lp TEXT, up TEXT, dest TEXT, wid TEXT,
  kind TEXT NOT NULL,                   -- ok / miss (well not found) / na (not a rig) / blank (no destination)
  lat REAL, lon REAL, status TEXT, field TEXT, contact TEXT
);
CREATE INDEX IF NOT EXISTS loads_by_list ON loads(list_id);
CREATE TABLE IF NOT EXISTS change_log (id INTEGER PRIMARY KEY, at TEXT NOT NULL, action TEXT NOT NULL);

-- ---------- Distances and invoicing ----------
CREATE TABLE IF NOT EXISTS route_points (     -- fixed start of every route: Duqm, then Haima
  step INTEGER PRIMARY KEY, name TEXT NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL
);
-- Destination key: W + well ID (W34695), or P + name in capitals without spaces (PNIMRWAREHOUSE)
CREATE TABLE IF NOT EXISTS places (           -- locations typed in by hand; these win over the well list
  place_key TEXT PRIMARY KEY, name TEXT NOT NULL,
  lat REAL NOT NULL CHECK (lat BETWEEN -90 AND 90),
  lon REAL NOT NULL CHECK (lon BETWEEN -180 AND 180)
);
CREATE TABLE IF NOT EXISTS destinations (     -- destination memory
  place_key TEXT PRIMARY KEY, name TEXT NOT NULL,
  lat REAL, lon REAL,
  location_from TEXT NOT NULL DEFAULT '' CHECK (location_from IN ('','well','saved','local')),
  haima_km REAL,                              -- driving distance Haima -> destination
  first_used TEXT NOT NULL DEFAULT '', last_used TEXT NOT NULL DEFAULT '',
  confirmed_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS destination_items (
  place_key TEXT NOT NULL REFERENCES destinations(place_key) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('other_name','unloading_point','load_no')),
  value TEXT NOT NULL,
  PRIMARY KEY (place_key, kind, value)
);

-- ---------- Wells with no location ----------
CREATE TABLE IF NOT EXISTS missing_wells (
  well_id TEXT PRIMARY KEY, name TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','fixed')),
  cause TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '',
  first_used TEXT NOT NULL DEFAULT '', last_used TEXT NOT NULL DEFAULT '',
  logged_on TEXT NOT NULL DEFAULT '',
  fixed_on TEXT NOT NULL DEFAULT '', fixed_how TEXT NOT NULL DEFAULT '',
  in_list INTEGER NOT NULL DEFAULT 0,         -- was it in the well list at the last weekly check
  missed_checks INTEGER NOT NULL DEFAULT 0,   -- how many weekly lists did not have it
  updated_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS missing_well_items (
  well_id TEXT NOT NULL REFERENCES missing_wells(well_id) ON DELETE CASCADE,
  kind TEXT NOT NULL CHECK (kind IN ('other_name','unloading_point','load_no','source')),
  value TEXT NOT NULL,
  PRIMARY KEY (well_id, kind, value)
);
CREATE TABLE IF NOT EXISTS well_checks (      -- one row for each weekly well list check
  checked_at TEXT PRIMARY KEY, source TEXT NOT NULL, wells_in_list INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS well_check_items (
  checked_at TEXT NOT NULL REFERENCES well_checks(checked_at) ON DELETE CASCADE,
  result TEXT NOT NULL CHECK (result IN ('found','still_missing','lost')),
  well_id TEXT NOT NULL,
  PRIMARY KEY (checked_at, result, well_id)
);
