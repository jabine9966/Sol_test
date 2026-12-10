#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Trigger the SOL signal-tracking GitHub Actions workflow.

The script only dispatches the workflow. It does not fetch market data
or evaluate signals. Keep GITHUB_TOKEN on the server; never commit it.
"""

import json
import logging
import os
import sys
import time
import urllib.error
import urllib.request

OWNER = "jabine9966"
REPOSITORY = "Sol_test"
WORKFLOW = "track-signals.yml"
BRANCH = "main"

API_URL = (
    f"https://api.github.com/repos/{OWNER}/{REPOSITORY}"
    f"/actions/workflows/{WORKFLOW}/dispatches"
)

TOKEN = os.environ.get("GITHUB_TOKEN")
MAX_ATTEMPTS = 3
RETRY_SECONDS = 10
REQUEST_TIMEOUT = 20

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler(sys.stdout)],
)


def trigger_workflow() -> bool:
    if not TOKEN:
        logging.error("GITHUB_TOKEN environment variable is missing.")
        return False

    headers = {
        "Accept": "application/vnd.github+json",
        "Authorization": f"Bearer {TOKEN}",
        "X-GitHub-Api-Version": "2022-11-28",
        "Content-Type": "application/json",
        "User-Agent": "SOL-Actions-Trigger",
    }

    body = json.dumps({"ref": BRANCH}).encode("utf-8")
    request = urllib.request.Request(
        API_URL,
        data=body,
        headers=headers,
        method="POST",
    )

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            logging.info(
                "Dispatching %s/%s workflow %s on %s (attempt %s/%s).",
                OWNER, REPOSITORY, WORKFLOW, BRANCH,
                attempt, MAX_ATTEMPTS,
            )

            with urllib.request.urlopen(
                request, timeout=REQUEST_TIMEOUT
            ) as response:
                status = response.status

            if 200 <= status < 300:
                logging.info("GitHub accepted the dispatch request (HTTP %s).", status)
                return True

            logging.error("Unexpected HTTP status: %s", status)

        except urllib.error.HTTPError as exc:
            details = exc.read().decode("utf-8", errors="replace")
            logging.error("GitHub HTTP %s: %s", exc.code, details[:1000])

            # Authentication, permission, missing workflow, and invalid
            # dispatch configuration errors will not be fixed by retrying.
            if exc.code in (400, 401, 403, 404, 422):
                return False

            # Retry rate limits and temporary server errors.
            if exc.code != 429 and exc.code < 500:
                return False

        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            logging.error("Network/connection error: %s", exc)

        if attempt < MAX_ATTEMPTS:
            logging.info("Retrying in %s seconds.", RETRY_SECONDS)
            time.sleep(RETRY_SECONDS)

    logging.error("Dispatch failed after %s attempts.", MAX_ATTEMPTS)
    return False


if __name__ == "__main__":
    logging.info("SOL GitHub Actions trigger started.")
    ok = trigger_workflow()
    logging.info("Trigger process finished: %s", "SUCCESS" if ok else "FAILED")
    sys.exit(0 if ok else 1)
