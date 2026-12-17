"""Create and manage staff accounts (run on the server computer).

    python manage_users.py add admin1 admin        asks for a password (not shown)
    python manage_users.py add nurse2 coordinator
    python manage_users.py list
    python manage_users.py passwd nurse2
    python manage_users.py role nurse2 doctor
    python manage_users.py disable nurse2          (enable to undo)
    python manage_users.py audit                   show the audit log and check its chain

Roles: viewer, coordinator, doctor, admin. Add --data-dir to use another folder.
Passwords are never put on the command line, so they do not end up in shell history.
"""
import argparse
import getpass
from pathlib import Path

from dialysis.audit import AuditLog
from dialysis.auth import ROLES, AuthError, UserStore


def ask_password():
    first = getpass.getpass("New password (at least 10 characters): ")
    if first != getpass.getpass("Repeat the password: "):
        raise AuthError("The two passwords are different.")
    return first


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data-dir", default=str(Path(__file__).with_name("data")))
    sub = parser.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add"); add.add_argument("username"); add.add_argument("role", choices=ROLES)
    sub.add_parser("list")
    for name in ("passwd", "disable", "enable"):
        sub.add_parser(name).add_argument("username")
    role = sub.add_parser("role"); role.add_argument("username"); role.add_argument("role", choices=ROLES)
    sub.add_parser("audit")
    args = parser.parse_args(argv)
    users = UserStore(args.data_dir)
    log = AuditLog(args.data_dir)
    try:
        if args.cmd == "add":
            users.add(args.username, args.role, ask_password())
            log.write("(console)", "-", "user_add", args.username, args.role)
            print(f"User {args.username} ({args.role}) created.")
        elif args.cmd == "list":
            for u in users.list():
                flags = ("disabled " if u["disabled"] else "") + ("locked" if u["locked"] else "")
                print(f"{u['username']:<20} {u['role']:<12} {flags}")
        elif args.cmd == "passwd":
            users.set_password(args.username, ask_password())
            log.write("(console)", "-", "password_reset", args.username)
            print("Password changed.")
        elif args.cmd in ("disable", "enable"):
            users.set_disabled(args.username, args.cmd == "disable")
            log.write("(console)", "-", f"user_{args.cmd}", args.username)
            print(f"User {args.username} {args.cmd}d.")
        elif args.cmd == "role":
            users.set_role(args.username, args.role)
            log.write("(console)", "-", "user_role", args.username, args.role)
            print(f"User {args.username} is now {args.role}.")
        elif args.cmd == "audit":
            ok, count, message = log.verify()
            print(("OK: " if ok else "PROBLEM: ") + message)
            for r in reversed(log.read(50)):
                print(f"{r['time']}  {r['user']:<14}{r['action']:<16}{r['target']:<10}{r['detail']}")
    except AuthError as error:
        raise SystemExit(f"Error: {error}")


if __name__ == "__main__":
    main()
