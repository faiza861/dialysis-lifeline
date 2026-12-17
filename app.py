"""Start the web screen.

DEMO (fictional data, this computer only, no login):
    python app.py

LIVE (your own region file, staff accounts, real clock):
    python manage_users.py add admin1 admin          # once
    python app.py --live --region region.json
    python app.py --live --region region.json --host 0.0.0.0 --cert cert.pem --key key.pem \
                  --allowed-host dialysis.clinic.local

Then open the address it prints in Chrome or Edge. Press Ctrl+C to stop.
Works with no internet; online road-report sync is optional (--sync-url).
"""
import argparse
import ipaddress
import logging
import ssl
import sys
from pathlib import Path

from dialysis import config, ml
from dialysis.audit import AuditLog
from dialysis.auth import AuthError, Sessions, UserStore
from dialysis.backup import Backups
from dialysis.planner import Planner
from dialysis.region import RegionError, load_region
from dialysis.server import Security, make_server
from dialysis.storage import Storage
from dialysis.sync import check_url


def is_loopback(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def build_ssl(cert, key):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(cert, key)
    return context


def main(argv=None):
    parser = argparse.ArgumentParser(description="DialysisLifeline planner")
    parser.add_argument("--live", action="store_true",
                        help="live mode: staff log-in, your region file, real clock, no demo data")
    parser.add_argument("--region", help="region JSON file (required with --live)")
    parser.add_argument("--sync-url", help="https address of a road-report JSON feed")
    parser.add_argument("--host", default=config.HOST,
                        help="address to listen on (default 127.0.0.1 = this computer only)")
    parser.add_argument("--port", type=int, default=config.PORT)
    parser.add_argument("--cert", help="TLS certificate file (https for the local network)")
    parser.add_argument("--key", help="TLS private key file")
    parser.add_argument("--allowed-host", action="append", default=[],
                        help="a name or IP people use in the browser (repeat if several)")
    parser.add_argument("--allow-insecure-http", action="store_true",
                        help="allow log-ins over plain http on a network (NOT recommended)")
    parser.add_argument("--data-dir", default=str(Path(__file__).with_name("data")),
                        help="folder for saved patients, road reports, users and the audit log")
    parser.add_argument("--log-file", help="also write server messages to this file")
    args = parser.parse_args(argv)

    if args.sync_url:
        try:
            check_url(args.sync_url)
        except ValueError as error:
            parser.error(f"--sync-url: {error}")
    if bool(args.cert) != bool(args.key):
        parser.error("--cert and --key must be given together.")
    network = not is_loopback(args.host)
    if network and not args.live:
        parser.error("Listening on the network needs --live (accounts). Demo mode is for this computer only.")
    if args.live and not args.region:
        parser.error("--live needs --region region.json (create one: python manage_region.py template > region.json)")
    if network and not args.cert and not args.allow_insecure_http:
        parser.error("Listening on a network without https would send passwords in clear text. "
                     "Use --cert and --key, or (not recommended) --allow-insecure-http.")
    if network and not args.allowed_host:
        parser.error("Give the name people will type in the browser with --allowed-host NAME.")

    if args.log_file:
        logging.basicConfig(filename=args.log_file, level=logging.INFO,
                            format="%(asctime)s %(message)s")

    region, warnings = None, []
    if args.region:
        try:
            region, warnings = load_region(args.region)
        except RegionError as error:
            raise SystemExit(f"Region file problem: {error}")

    data_dir = Path(args.data_dir)
    security = ssl_context = None
    if args.live:
        users = UserStore(data_dir)
        try:
            if not users.exists():
                raise SystemExit("No staff accounts yet. Create the first one:\n"
                                 "    python manage_users.py add admin1 admin")
        except AuthError as error:
            raise SystemExit(str(error))
        security = Security(users, Sessions(), AuditLog(data_dir),
                            secure_cookie=bool(args.cert))
    if args.cert:
        try:
            ssl_context = build_ssl(args.cert, args.key)
        except (OSError, ssl.SSLError) as error:
            raise SystemExit(f"Cannot use the certificate/key: {error}")

    print("Training the travel-time and follow-up models on synthetic data...")
    ml.get_models(region.speeds if region else None)
    backups = Backups(data_dir) if args.live else None
    storage = Storage(data_dir, world=region, live=args.live, backups=backups)
    planner = Planner(storage, sync_url=args.sync_url, region=region,
                      region_warnings=warnings, live=args.live)
    try:
        server = make_server(planner, args.host, args.port, security=security,
                             ssl_context=ssl_context, allowed_hosts=args.allowed_host)
    except OSError as error:
        raise SystemExit(f"Could not start on port {args.port}: {error}\n"
                         "Close the other copy of the program or use --port 8001.")
    if backups:
        backups.make("start")
    scheme = "https" if ssl_context else "http"
    print(config.LIVE_NOTICE if args.live else config.DATA_NOTICE)
    print("Mode:", "LIVE (log-in required)" if args.live else "DEMO (fictional data, no log-in)")
    if region:
        print(f"Region: {region.name} ({len(region.places)} places, {len(region.roads)} roads)")
    for w in warnings:
        print("Region warning:", w)
    print(f"Saved data folder: {data_dir}")
    print("Online sync:", "set up" if args.sync_url else "not set up (offline mode)")
    shown = args.allowed_host[0] if args.allowed_host else args.host
    print(f"Open {scheme}://{shown}:{args.port}   (press Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
