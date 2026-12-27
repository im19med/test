RIG LOCATOR - PYTHON VERSION

Start:  double-click start.bat. The page opens at http://127.0.0.1:8766
        Keep the black window open while you work. Close it to stop.
Needs:  Python 3.9 or newer from python.org. Nothing else to install.

FILES
  rig_locator.py   The program: opens the page, receives changes, makes backups
  storage.py       Moves data between the page and the database tables
  database.js      Connects the page to the program, and adds "Saved lists"
  start.bat        Starts the program on Windows
It also uses the "Rig Locator web files" and "Rig Locator database" folders beside this one.
Keep the three folders together.

YOUR DATA
  Database:  %LOCALAPPDATA%\RigLocator\rig_locator.db   (paste the folder into File Explorer)
  Backups:   %LOCALAPPDATA%\RigLocator\backups          (made at every start; the newest 20 are kept)
  To restore: close the program, then copy a backup over rig_locator.db.
  The database is outside OneDrive because syncing an open database can damage it.
  Each computer has its own database. Use "Save memory file" and "Load memory file" on the
  Invoicing page to move destination memory and missing wells between computers.

Only this computer can open the page, and there is no login. Do not put it on a network without adding one.
