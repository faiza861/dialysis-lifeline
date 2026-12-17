"""List, make and restore backups of the saved data (patients, reports, users, audit log).

    python backup_restore.py list
    python backup_restore.py backup
    python backup_restore.py restore 20261209-101500        stop the program first!

The program also makes a backup at start-up and (at most every 2 minutes) after changes.
Copy the data/backups folder to a USB stick or another computer regularly.
"""
import argparse
from pathlib import Path

from dialysis.backup import Backups


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", default=str(Path(__file__).with_name("data")))
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list"); sub.add_parser("backup")
    sub.add_parser("restore").add_argument("name")
    args = parser.parse_args(argv)
    b = Backups(args.data_dir)
    if args.cmd == "list":
        print("\n".join(b.list()) or "No backups yet.")
    elif args.cmd == "backup":
        print("Backup:", b.make("manual") or "nothing to back up yet")
    else:
        try:
            b.restore(args.name)
        except ValueError as error:
            raise SystemExit(f"Error: {error}")
        print(f"Restored {args.name}. The previous data was saved as a 'before-restore' backup.")


if __name__ == "__main__":
    main()
