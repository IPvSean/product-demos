#!/usr/bin/env python3
"""Idempotent CloudWatch alarm + EventBridge → SQS for nginx-down events.

CloudWatch Agent publishes procstat_lookup_pid_count in namespace APD/Nginx.
When nginx is stopped, that metric is 0 and the alarm goes ALARM. EventBridge
posts a ticket-shaped JSON body onto the demo SQS queue (string issue_id).
"""
from __future__ import annotations

import json
import os
import sys


def _session(profile: str | None):
    import boto3

    # Empty AWS_PROFILE="" from Ansible env makes boto3 look up profile ().
    popped = os.environ.pop("AWS_PROFILE", None)
    profile = profile or popped or None
    if profile == "":
        profile = None
    if os.environ.get("AWS_ACCESS_KEY_ID") or not profile:
        return boto3.Session()
    return boto3.Session(profile_name=profile)


def _upsert_queue_policy(sqs, queue_url: str, queue_arn: str, rule_arn: str) -> None:
    attrs = sqs.get_queue_attributes(QueueUrl=queue_url, AttributeNames=["Policy"])
    raw = attrs.get("Attributes", {}).get("Policy")
    policy = json.loads(raw) if raw else {"Version": "2012-10-17", "Statement": []}
    statements = policy.get("Statement") or []
    if isinstance(statements, dict):
        statements = [statements]
    sid = "AllowEventBridgeNginxAlarm"
    statements = [item for item in statements if item.get("Sid") != sid]
    statements.append(
        {
            "Sid": sid,
            "Effect": "Allow",
            "Principal": {"Service": "events.amazonaws.com"},
            "Action": "sqs:SendMessage",
            "Resource": queue_arn,
            "Condition": {"ArnEquals": {"aws:SourceArn": rule_arn}},
        }
    )
    policy["Statement"] = statements
    sqs.set_queue_attributes(
        QueueUrl=queue_url,
        Attributes={"Policy": json.dumps(policy)},
    )


def main() -> int:
    region = os.environ.get("AWS_DEFAULT_REGION") or "us-east-2"
    queue_name = os.environ.get("QUEUE_NAME") or "aap-bedrock-troubleshooting"
    alarm_name = os.environ.get("ALARM_NAME") or "apd-nginx-process-missing"
    rule_name = os.environ.get("RULE_NAME") or "apd-nginx-unhealthy-to-sqs"
    host = os.environ.get("TARGET_HOST") or "aws-rhel10"
    metric_host = (os.environ.get("METRIC_HOST") or "").strip()
    if not metric_host:
        raise SystemExit(
            "METRIC_HOST is empty. The procstat series includes a host "
            "dimension; gather facts on aws-rhel10 before PutMetricAlarm."
        )
    profile = os.environ.get("AWS_PROFILE") or None
    purge = os.environ.get("PURGE_QUEUE", "1") == "1"

    session = _session(profile)
    sts = session.client("sts", region_name=region)
    sqs = session.client("sqs", region_name=region)
    cloudwatch = session.client("cloudwatch", region_name=region)
    events = session.client("events", region_name=region)

    account = sts.get_caller_identity()["Account"]
    try:
        queue_url = sqs.get_queue_url(QueueName=queue_name)["QueueUrl"]
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(
            f"SQS queue {queue_name} was not found in {region}. "
            "Run Infrastructure | AWS - Setup SQS Queue (Bedrock) first. "
            f"({exc})"
        ) from exc
    queue_arn = sqs.get_queue_attributes(
        QueueUrl=queue_url, AttributeNames=["QueueArn"]
    )["Attributes"]["QueueArn"]
    rule_arn = f"arn:aws:events:{region}:{account}:rule/{rule_name}"

    cloudwatch.put_metric_alarm(
        AlarmName=alarm_name,
        AlarmDescription=(
            "APD Bedrock demo: nginx process missing on the Cloud Stack host. "
            "EventBridge maps ALARM to the troubleshooting SQS queue."
        ),
        Namespace="APD/Nginx",
        MetricName="procstat_lookup_pid_count",
        Dimensions=[
            dim
            for dim in [
                {"Name": "exe", "Value": "nginx"},
                {"Name": "host", "Value": metric_host} if metric_host else None,
                {"Name": "pid_finder", "Value": "native"},
            ]
            if dim is not None
        ],
        Statistic="Average",
        Period=60,
        EvaluationPeriods=1,
        DatapointsToAlarm=1,
        Threshold=1.0,
        ComparisonOperator="LessThanThreshold",
        TreatMissingData="breaching",
        ActionsEnabled=False,
    )

    events.put_rule(
        Name=rule_name,
        Description="APD nginx-down CloudWatch alarm → troubleshooting SQS",
        EventBusName="default",
        State="ENABLED",
        EventPattern=json.dumps(
            {
                "source": ["aws.cloudwatch"],
                "detail-type": ["CloudWatch Alarm State Change"],
                "detail": {
                    "alarmName": [alarm_name],
                    "state": {"value": ["ALARM"]},
                },
            }
        ),
    )
    _upsert_queue_policy(sqs, queue_url, queue_arn, rule_arn)

    body = {
        "issue_id": "cw-<time>",
        "host": host,
        "summary": f"nginx is not running on {host}",
        "severity": "high",
        "source": "cloudwatch-alarm",
        "service": "nginx",
        "requested_action": "bedrock_troubleshoot",
    }
    events.put_targets(
        Rule=rule_name,
        EventBusName="default",
        Targets=[
            {
                "Id": "apd-nginx-sqs",
                "Arn": queue_arn,
                "InputTransformer": {
                    "InputPathsMap": {"time": "$.time"},
                    "InputTemplate": json.dumps(body, separators=(",", ":")),
                },
            }
        ],
    )

    purged = False
    if purge:
        try:
            sqs.purge_queue(QueueUrl=queue_url)
            purged = True
        except Exception as exc:  # noqa: BLE001
            if "PurgeQueueInProgress" not in str(exc):
                raise

    print(
        json.dumps(
            {
                "queue_url": queue_url,
                "queue_arn": queue_arn,
                "alarm_name": alarm_name,
                "rule_name": rule_name,
                "rule_arn": rule_arn,
                "purged": purged,
            }
        )
    )
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 — surface AWS/SCP errors to Ansible
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from exc
