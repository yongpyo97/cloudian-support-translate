"""Copy stopped Windows service data into an empty Linux staging directory."""

import argparse
import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path


def migrate(settings_file, database_file, destination, branding_file=None):
    if destination.exists():
        raise ValueError("Choose a new destination directory.")
    with settings_file.open(encoding="utf-8-sig") as file:
        settings = json.load(file)
    settings.pop("background_token", None)
    settings.pop("protected_password", None)
    for account in settings.get("accounts", []):
        account.pop("protected_password", None)
    if branding_file:
        with branding_file.open(encoding="utf-8-sig") as file:
            settings["company_name"] = json.load(file).get("company_name", "")
    settings["web_paused"] = True
    os.umask(0o077)
    destination.mkdir(mode=0o700)
    source = database_file.resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(source, uri=True)) as old:
        if old.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("The Windows SQLite database failed its integrity check.")
        with closing(sqlite3.connect(destination / "settings.sqlite3")) as new:
            old.backup(new)
    with (destination / "settings.json").open("x", encoding="utf-8") as file:
        json.dump(settings, file, ensure_ascii=False, indent=2)
        file.write("\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("settings", type=Path)
    parser.add_argument("database", type=Path)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--branding", type=Path)
    args = parser.parse_args()
    migrate(args.settings, args.database, args.destination, args.branding)


if __name__ == "__main__":
    main()
