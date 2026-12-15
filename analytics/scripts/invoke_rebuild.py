"""Invoke AnalysisEngine controlled rebuild (suppresses price alert emails)."""

import argparse
import json

import boto3
from seed_dev import get_stack_outputs


def main() -> int:
    parser = argparse.ArgumentParser(description="Invoke AnalysisEngine rebuild job")
    parser.add_argument("--stack-name", default="agripulse-int-analytics")
    parser.add_argument("--region", default="ap-southeast-1")
    parser.add_argument("--profile", default=None)
    parser.add_argument("--region-id", default=None, help="Optional single weatherRegionId")
    args = parser.parse_args()

    session = boto3.Session(profile_name=args.profile, region_name=args.region)
    cf = session.client("cloudformation")
    lam = session.client("lambda")

    outputs = get_stack_outputs(cf, args.stack_name)
    fn_name = outputs["AnalysisEngineFunctionName"]

    payload = {"job": "rebuild"}
    if args.region_id:
        payload["regionId"] = args.region_id

    resp = lam.invoke(
        FunctionName=fn_name,
        InvocationType="RequestResponse",
        Payload=json.dumps(payload).encode("utf-8"),
    )
    body = resp["Payload"].read().decode("utf-8")
    print(body)
    return 0 if resp.get("FunctionError") is None else 1


if __name__ == "__main__":
    raise SystemExit(main())
