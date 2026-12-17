"""Online sync: download a JSON feed of road reports over https.

Offline-first means the core work never needs the network. Sync only ADDS
newer information. If anything goes wrong, the data already saved on this
computer is left exactly as it was.

Rules
  * the address must start with https://  (plain http is allowed ONLY for
    this computer itself, 127.0.0.1 / localhost, so the tests can run a local
    server; the host is compared properly, not by string prefix)
  * redirects are followed only to addresses that pass the same check
  * the feed may be at most MAX_FEED_BYTES and must be a JSON list
  * one bad entry rejects the whole feed
"""
import http.client
import json
import urllib.error
import urllib.parse
import urllib.request

from . import config
from .reports import merge_reports, road_keys_of, utc_now

LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1")


class SyncUnavailable(Exception):
    """The network or the server could not be reached."""


def check_url(url):
    """Raise ValueError unless the address is acceptable."""
    if not isinstance(url, str) or not url.strip():
        raise ValueError("no sync address was given")
    parts = urllib.parse.urlsplit(url.strip())
    host = parts.hostname
    if not host:
        raise ValueError("the sync address is not a valid web address")
    if parts.username or parts.password:
        raise ValueError("the sync address must not contain a user name or password")
    if parts.scheme == "https":
        return url.strip()
    if parts.scheme == "http" and host in LOOPBACK_HOSTS:
        return url.strip()
    raise ValueError("the sync address must start with https://")


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    """Refuse a redirect to http:// (a downgrade) or to anything unacceptable."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url, ssl_context=None):
    """Return the parsed feed (a list). Raises SyncUnavailable or ValueError."""
    url = check_url(url)
    handlers = [_CheckedRedirects()]
    if ssl_context is not None:
        handlers.append(urllib.request.HTTPSHandler(context=ssl_context))
    opener = urllib.request.build_opener(*handlers)
    try:
        with opener.open(url, timeout=config.SYNC_TIMEOUT_SECONDS) as response:
            raw = response.read(config.MAX_FEED_BYTES + 1)
    except (OSError, http.client.HTTPException) as error:
        # URLError, HTTPError, timeouts, TLS errors and dropped connections
        raise SyncUnavailable(str(error)) from error
    if len(raw) > config.MAX_FEED_BYTES:
        raise ValueError("the feed is too large")
    try:
        feed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("the feed is not valid JSON") from None
    if not isinstance(feed, list):
        raise ValueError("the feed must be a JSON list of road reports")
    return feed


def sync_now(url, storage, world, ssl_context=None, now=None):
    """Download, merge and save. Returns {"ok": bool, "message": str, "changed": int}.

    Saved data is only replaced after the WHOLE feed has been checked and
    merged. Any failure leaves the saved reports untouched.
    """
    now = now or utc_now()
    if not url:
        return _record(storage, now, False, 0,
                       "Offline mode: no sync address was given. Using saved data.")
    try:
        feed = download(url, ssl_context)
        reports = storage.load_reports()              # a copy we may change freely
        changed = merge_reports(reports, feed, road_keys_of(world), now)
        storage.save_reports(reports)
    except SyncUnavailable:
        return _record(storage, now, False, 0,
                       "Could not reach the sync address. Using saved data.")
    except ValueError as error:
        return _record(storage, now, False, 0,
                       f"The online feed was rejected ({error}). Using saved data.")
    except OSError:
        return _record(storage, now, False, 0,
                       "The feed was fine but could not be saved to disk. "
                       "Saved data was not changed.")
    return _record(storage, now, True, changed,
                   f"Online sync worked: {changed} newer road report(s).")


def _record(storage, now, ok, changed, message):
    """Remember the last attempt so the dashboard can show it after a restart."""
    try:
        storage.save_meta(dict(last_sync=dict(at=now.isoformat(), ok=ok, message=message)))
    except OSError:
        pass                                          # status is nice-to-have only
    return dict(ok=ok, message=message, changed=changed)
