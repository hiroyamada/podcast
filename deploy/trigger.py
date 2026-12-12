"""Start the daily GitHub Actions workflow. Run on the box by the podcast-trigger timers:
04:30 for the Economist, 08:00 (Tue-Sat) for the WSJ.

GitHub's own `schedule:` trigger turned out to be late by hours or to skip days, so the box
starts the run itself with a fine-grained token that can only start workflows in this repo
(SSM /podcast/github_dispatch_token). The token is never printed.

TRIGGER_SOURCE (economist | wsj), if set, is passed as the workflow's `source` input; unset
sends no inputs (the workflow's defaults).
"""
import json
import os
import sys
import urllib.error
import urllib.request

import boto3

WORKFLOW = "daily.yml"


def dispatch_body(environ=os.environ) -> dict:
    body: dict = {"ref": "main"}
    if environ.get("TRIGGER_SOURCE"):
        body["inputs"] = {"source": environ["TRIGGER_SOURCE"]}
    return body


def main() -> None:
    repo = os.environ["GITHUB_REPO"]  # owner/name, set by deploy/setup-box.sh
    region = os.environ.get("AWS_REGION", "ap-northeast-1")
    token = boto3.client("ssm", region_name=region).get_parameter(
        Name="/podcast/github_dispatch_token", WithDecryption=True)["Parameter"]["Value"].strip()
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/actions/workflows/{WORKFLOW}/dispatches",
        data=json.dumps(dispatch_body()).encode(),
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(f"started {WORKFLOW} on main: HTTP {r.status}")
    except urllib.error.HTTPError as e:
        sys.exit(f"GitHub refused the dispatch: HTTP {e.code} {e.read()[:300]!r}")


if __name__ == "__main__":
    main()
