"""
Microsoft Graph API authentication via MSAL.
Uses device code flow + local token cache for persistent login.
"""

import json
import os
import sys
import msal

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "config.json")
CACHE_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "ms_token_cache.bin")


def load_config():
    if not os.path.exists(CONFIG_PATH):
        print(f"ERROR: config.json not found at {CONFIG_PATH}", file=sys.stderr)
        print("Copy config.example.json to config.json and fill in your client_id.", file=sys.stderr)
        sys.exit(1)
    with open(CONFIG_PATH) as f:
        return json.load(f)["microsoft"]


def build_msal_app(config, cache=None):
    return msal.PublicClientApplication(
        config["client_id"],
        authority=config["authority"],
        token_cache=cache,
    )


def load_cache():
    cache = msal.SerializableTokenCache()
    if os.path.exists(CACHE_PATH):
        with open(CACHE_PATH, "r") as f:
            cache.deserialize(f.read())
    return cache


def save_cache(cache):
    if cache.has_state_changed:
        os.makedirs(os.path.dirname(CACHE_PATH), exist_ok=True)
        fd = os.open(CACHE_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(cache.serialize())


def get_token(config=None):
    """
    Get a valid access token. Uses cached token if available,
    otherwise initiates device code flow.
    Returns the access token string.
    """
    if config is None:
        config = load_config()

    cache = load_cache()
    app = build_msal_app(config, cache)
    scopes = config["scopes"]

    # Try to get token silently from cache
    accounts = app.get_accounts()
    if accounts:
        result = app.acquire_token_silent(scopes, account=accounts[0])
        if result and "access_token" in result:
            save_cache(cache)
            return result["access_token"]

    # No cached token — use device code flow
    flow = app.initiate_device_flow(scopes=scopes)
    if "user_code" not in flow:
        print(f"ERROR: Failed to create device flow: {json.dumps(flow, indent=2)}", file=sys.stderr)
        sys.exit(1)

    print(flow["message"], file=sys.stderr)
    result = app.acquire_token_by_device_flow(flow)

    if "access_token" in result:
        save_cache(cache)
        return result["access_token"]
    else:
        print(f"ERROR: Authentication failed: {json.dumps(result, indent=2)}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    token = get_token()
    print("Authentication successful. Token cached.")
