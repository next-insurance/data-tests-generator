#!/usr/bin/env python3
"""
Used by Terraform external data source to list Bedrock inference profile ARNs.
Returns ACTIVE inference profiles (SYSTEM_DEFINED) for Amazon and Anthropic only.
Uses list-inference-profiles. Reads query JSON from stdin (region); outputs JSON
with model_arns_json key. Uses AWS CLI v2 only (no boto3). Tries 'aws2' then 'aws'.
"""
import json
import subprocess
import sys


def main():
    query = json.load(sys.stdin)
    region = query.get("region", "us-west-2")

    arns = []
    next_token = None
    for aws_bin in ("aws2", "aws"):
        try:
            while True:
                cmd = [
                    aws_bin,
                    "bedrock",
                    "list-inference-profiles",
                    "--region",
                    region,
                    "--output",
                    "json",
                ]
                if next_token:
                    cmd += ["--starting-token", next_token]
                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                )
                if result.returncode != 0:
                    break
                data = json.loads(result.stdout)
                for summary in data.get("inferenceProfileSummaries", []):
                    if summary.get("status") != "ACTIVE":
                        continue
                    arn = summary.get("inferenceProfileArn")
                    if not arn:
                        continue
                    # Keep only Amazon and Anthropic (profile id is e.g. us.anthropic.* or us.amazon.*)
                    profile_id = arn.split("/")[-1].lower()
                    if not (profile_id.startswith("us.anthropic.") or profile_id.startswith("us.amazon.")):
                        continue
                    arns.append(arn)
                next_token = data.get("nextToken")
                if not next_token:
                    print(json.dumps({"model_arns_json": json.dumps(arns)}))
                    return
        except FileNotFoundError:
            continue
        if result.returncode != 0:
            if "Unknown options" not in (result.stderr or "") and "not found" not in (result.stderr or "").lower():
                sys.stderr.write(result.stderr or result.stdout or "Unknown error\n")
                sys.exit(1)

    sys.stderr.write(
        "AWS CLI v2 required (Bedrock not in v1). Install: "
        "https://docs.aws.amazon.com/cli/latest/userguide/install-cliv2.html\n"
    )
    sys.exit(1)


if __name__ == "__main__":
    main()
