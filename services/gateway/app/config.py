"""
Environment-driven settings. The signing keys and POSTGRES_DSN are read with
os.environ[...] (not .get) on purpose: a missing key in any environment
(local compose, Azure app settings, Key Vault) should crash the container at
boot instead of silently signing tokens with a default.
"""

import json
import os

ENV = os.environ.get("ENV", "local")

POSTGRES_DSN = os.environ["POSTGRES_DSN"]

# ES256: the gateway alone holds the private key and signs access tokens. The
# public keys, by key id, are what every verifier (this gateway and the judge)
# checks against. Rotation: add the new public key everywhere, switch
# JWT_KEY_ID, wait one access TTL, drop the old key.
JWT_PRIVATE_KEY = os.environ["JWT_PRIVATE_KEY"]
JWT_KEY_ID = os.environ["JWT_KEY_ID"]
JWT_PUBLIC_KEYS: dict[str, str] = json.loads(os.environ["JWT_PUBLIC_KEYS"])
if JWT_KEY_ID not in JWT_PUBLIC_KEYS:
    raise RuntimeError(f"JWT_KEY_ID {JWT_KEY_ID!r} has no entry in JWT_PUBLIC_KEYS")
JWT_ISSUER = "sentinel-gateway"
JWT_AUDIENCE = "sentinel"

# Backend service base URLs. Default to the compose service names; override to
# point at services running elsewhere.
JUDGE_URL = os.environ.get("JUDGE_URL", "http://judge:8000")
DATA_URL = os.environ.get("DATA_URL", "http://data:8000")
RCA_URL = os.environ.get("RCA_URL", "http://rca:8000")
MONITORING_URL = os.environ.get("MONITORING_URL", "http://monitoring:8000")
# Demo incident injector: DEMO_MODE mounts the /api/demo routes (local compose, Azure demo); INCOMING_URL is where they forward.
DEMO_MODE = os.environ.get("DEMO_MODE", "false").lower() == "true"
INCOMING_URL = os.environ.get("INCOMING_URL", "http://incoming:8000")
# The other stores the demo reset hides injected data from.
INGESTION_URL = os.environ.get("INGESTION_URL", "http://ingestion_cleaning:8000")
DETECTION_URL = os.environ.get("DETECTION_URL", "http://detection:8000")
FORECASTING_URL = os.environ.get("FORECASTING_URL", "http://forecasting:8000")

BOOTSTRAP_ADMIN_USER = os.environ.get("BOOTSTRAP_ADMIN_USER")
BOOTSTRAP_ADMIN_PASSWORD = os.environ.get("BOOTSTRAP_ADMIN_PASSWORD")

ACCESS_TTL_MIN = int(os.environ.get("ACCESS_TTL_MIN", "15"))
REFRESH_TTL_DAYS = int(os.environ.get("REFRESH_TTL_DAYS", "7"))

# Lockout: this many failed logins for one username inside the window locks it
# until the oldest of them ages out.
LOCKOUT_ATTEMPTS = 5
LOCKOUT_WINDOW_MIN = 15

# The notifier worker (python -m app.notifier): how often it polls, and how old
# a verdict must be before it's read, so one committed a moment late behind a
# newer one isn't skipped by the cursor.
NOTIFIER_POLL_S = float(os.environ.get("NOTIFIER_POLL_S", "30"))
NOTIFIER_SETTLE_S = 5
NOTIFICATION_RETENTION_DAYS = 30

# Refresh cookie only gets Secure off of local http compose; Azure sets ENV=production.
COOKIE_SECURE = ENV != "local"
