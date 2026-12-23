#!/usr/bin/env python3
"""Pick the first Bedrock model this account can Converse/Invoke.

ListFoundationModels is not enough: EOL models still list, and RHDP SCPs
deny inference-profile Invoke. Probe a tiny Converse call and print JSON.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

PREFERRED = [
    "amazon.nova-lite-v1:0",
    "amazon.nova-micro-v1:0",
    "amazon.nova-pro-v1:0",
    "us.anthropic.claude-sonnet-5-5",
    "global.anthropic.claude-sonnet-5-5",
    "us.anthropic.claude-haiku-4-5-20251001-v1:0",
    "global.anthropic.claude-haiku-4-5-20251001-v1:0",
    "us.anthropic.claude-3-5-haiku-20241022-v1:0",
    "anthropic.claude-3-5-haiku-20241022-v1:0",
    "amazon.titan-text-express-v1",
    "amazon.titan-text-lite-v1",
    "meta.llama3-8b-instruct-v1:0",
    "mistral.mistral-7b-instruct-v0:2",
]


def _session(profile: str | None):
    import boto3

    if os.environ.get("AWS_ACCESS_KEY_ID"):
        return boto3.Session()
    if profile:
        return boto3.Session(profile_name=profile)
    return boto3.Session()


def _short_error(exc: BaseException) -> str:
    text = str(exc).replace("\n", " ")
    return text[:240]


def _try_converse(runtime, model_id: str) -> None:
    runtime.converse(
        modelId=model_id,
        messages=[{"role": "user", "content": [{"text": "ping"}]}],
        inferenceConfig={"maxTokens": 8},
    )


def _list_extra_ids(control, limit: int) -> list[str]:
    extra: list[str] = []
    try:
        models = control.list_foundation_models().get("modelSummaries") or []
    except Exception as exc:  # noqa: BLE001 — probe continues on catalog errors
        print(f"list_foundation_models skipped: {_short_error(exc)}", file=sys.stderr)
        models = []
    for item in models:
        modalities = item.get("outputModalities") or []
        if "TEXT" not in modalities:
            continue
        lifecycle = ((item.get("modelLifecycle") or {}).get("status") or "").upper()
        if lifecycle in {"LEGACY", "EOL", "END_OF_LIFE"}:
            continue
        model_id = item.get("modelId") or ""
        if model_id:
            extra.append(model_id)
        if len(extra) >= limit:
            break
    try:
        profiles = control.list_inference_profiles().get("inferenceProfileSummaries") or []
    except Exception as exc:  # noqa: BLE001
        print(f"list_inference_profiles skipped: {_short_error(exc)}", file=sys.stderr)
        profiles = []
    for item in profiles:
        profile_id = item.get("inferenceProfileId") or ""
        if profile_id:
            extra.append(profile_id)
        if len(extra) >= limit * 2:
            break
    return extra


def _candidates(prefer: str, extra: list[str]) -> list[str]:
    ordered: list[str] = []
    seen: set[str] = set()
    for model_id in [prefer, *PREFERRED, *extra]:
        name = (model_id or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        ordered.append(name)
    return ordered


def select(region: str, prefer: str, profile: str | None, extra_limit: int) -> dict:
    session = _session(profile)
    runtime = session.client("bedrock-runtime", region_name=region)
    control = session.client("bedrock", region_name=region)
    extra = _list_extra_ids(control, extra_limit)
    tried = []
    for model_id in _candidates(prefer, extra):
        try:
            _try_converse(runtime, model_id)
        except Exception as exc:  # noqa: BLE001 — AccessDenied / EOL / Validation
            tried.append({"model_id": model_id, "ok": False, "error": _short_error(exc)})
            print(f"skip {model_id}: {_short_error(exc)}", file=sys.stderr)
            continue
        tried.append({"model_id": model_id, "ok": True, "error": None})
        print(f"using {model_id} in {region}", file=sys.stderr)
        return {
            "model_id": model_id,
            "region": region,
            "tried": tried,
        }
    return {"model_id": None, "region": region, "tried": tried}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--region", required=True)
    parser.add_argument("--prefer", default="")
    parser.add_argument(
        "--fallback-regions",
        default="us-east-1,us-west-2",
        help="Comma-separated extra regions if the survey region has no invokable model",
    )
    parser.add_argument("--profile", default="")
    parser.add_argument("--extra-limit", type=int, default=8)
    args = parser.parse_args()
    prefer = args.prefer.strip()
    profile = args.profile.strip() or None
    os.environ.pop("AWS_PROFILE", None)
    if os.environ.get("AWS_ACCESS_KEY_ID"):
        profile = None
    elif profile:
        os.environ["AWS_PROFILE"] = profile

    regions = [args.region]
    for item in args.fallback_regions.split(","):
        name = item.strip()
        if name and name not in regions:
            regions.append(name)

    tried_all = []
    for region in regions:
        result = select(region, prefer, profile, args.extra_limit)
        tried_all.extend(
            [{**row, "region": region} for row in result.get("tried") or []]
        )
        if result.get("model_id"):
            result["tried"] = tried_all
            print(json.dumps(result))
            return 0

    print(
        json.dumps(
            {
                "model_id": None,
                "region": None,
                "tried": tried_all,
            }
        )
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
