# Security

## What is built in
* Staff log-in with roles (viewer, coordinator, doctor, admin). Passwords are hashed with scrypt, never stored or logged; 5 wrong passwords lock an account for 15 minutes; one wrong-password message for every case.
* Sessions: random tokens in an HttpOnly, SameSite=Strict cookie (Secure over https), 30 minutes idle / 12 hours maximum, ended on password change.
* The server enforces roles on every request; the browser only hides buttons.
* Tamper-evident audit log (hash chain) of logins, changes and approvals. Patient codes only, no medical details.
* Requests that change data must be JSON, must not come from another web site (Origin check) and must use an allowed Host name.
* No `innerHTML`; strict Content-Security-Policy; no stack traces sent to the browser; CSV export guards against spreadsheet formula injection.
* Network use needs `--live`, https (or an explicit `--allow-insecure-http` override) and named hosts.
* Automatic backups; restore is a deliberate step.

## What is NOT built in (read before real use)
* **No encryption of saved files.** Use full-disk encryption (BitLocker or similar) and restrict who can sign in to the computer.
* The audit chain detects edits but a person with full folder access could rebuild it. Copy backups elsewhere.
* No two-factor log-in, no password reset by e-mail, no user-management screen (use `manage_users.py` on the server).
* Python's built-in `http.server` is fine for a handful of staff on one clinic network. It is not a hardened internet server. **Do not expose it to the public internet.** If you must, put a maintained reverse proxy (with its own rate limiting and TLS) in front and keep the app on loopback.
* This software has not had an independent security review or penetration test.

## Reporting a problem
Open a private security advisory on the GitHub repository, or contact the maintainer directly. Do not post exploit details, patient data or passwords in public issues.
