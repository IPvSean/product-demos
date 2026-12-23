# AWS Bedrock Automated Troubleshooting

Agentic troubleshooting on **aws-rhel10** from [Deploy Cloud Stack in AWS](../../cloud/docs/deploy-cloud-stack.md). Nginx is only the scenario: gather evidence → Bedrock plan (AAP MCP) → OpenFlake → approve → golden config / reject.

Upstream source: [ansible-tmm/aap-orchestrator-demos](https://github.com/ansible-tmm/aap-orchestrator-demos) (`aws-bedrock-automated-troubleshooting/`). Marketplace card: [AWS Bedrock Automated Troubleshooting](https://ansible-tmm.github.io/aap-orchestrator-demos/demos/aws-bedrock-automated-troubleshooting/).

Do **not** bind LiteMaaS on this workflow's agent steps. Use **APD Bedrock** from Setup Bedrock.

## Four install surfaces

| # | Installable | Where | Purpose |
|---|---|---|---|
| 1 | **Infrastructure ǀ AWS - Setup Bedrock** | APD setup workflow | Bedrock access + LiteLLM on aws-rhel10 → Controller **Bedrock AI** |
| 2 | **Infrastructure ǀ AWS - Setup Bedrock SQS Monitoring** | APD setup workflow | SQS queue + CloudWatch nginx-down → EventBridge → SQS + EDA → AO webhook |
| 3 | **Bedrock Demo - Inject Nginx Fault** | Seeded by AO Install | Presenter break (outside AO canvas); default **aws-rhel10** |
| 4 | **AWS Bedrock Automated Troubleshooting** | AO workflow + JTs | Manual + SQS triggers → remediate / close |

## Prerequisites

1. **Deploy Cloud Stack in AWS** so inventory has **aws-rhel10**
2. **Infrastructure ǀ AWS - Deploy Shared Services** (or OpenFlake alone) for ITSM
3. **Infrastructure ǀ Enable AAP MCP server on operator deployment** so Bedrock Plan Remediation can list job templates
4. AWS credential with Bedrock invoke + SQS in the lab region

## Presenter order

1. Run **Setup Bedrock** (region matching the stack). It preflights **aws-rhel10** in inventory (same pattern as Config Drift). Confirm job output prints an **https://** `base_url` / `api_key` / `model`, and Controller **Bedrock AI** is filled (AO rejects `http://` LLM endpoints). The job prefers Nova Lite (`amazon.nova-lite-v1:0`), then probes Converse until it finds a model this account can actually invoke (RHDP SCPs often deny Claude inference profiles). LiteLLM alias stays `bedrock-claude`.
2. Run **Infrastructure ǀ Enable AAP MCP server on operator deployment** (defaults `aap` / `aap`). Job output prints the MCP URL.
3. Run **Infrastructure ǀ Automation Orchestrator ǀ Install** (or re-run). Seed summary should show **AO Bedrock LLM**, **AO AAP MCP**, and that the webhook is ready.
4. Run **Setup Bedrock SQS Monitoring** (region only). It looks up the AO webhook from the cluster and fails with a run-Install-first message if AO is not seeded. This workflow also installs CloudWatch Agent on **aws-rhel10** (nginx process missing → EventBridge → the same SQS queue). Filebeat cannot output to SQS; this is the AWS-native hop. If CloudWatch fails, launch **Infrastructure | Setup Rulebook for Bedrock SQS** on its own.
5. Launch **Bedrock Demo - Inject Nginx Fault** (limit **aws-rhel10**).
6. Start the show either:
   - AO manual trigger **Manual Troubleshooting Start** (host default **aws-rhel10**), or
   - **Bedrock Demo - Publish Troubleshooting Event** (`target_host=aws-rhel10`) for an on-cue click, or
   - wait ~1 minute after inject for the CloudWatch alarm to enqueue the same payload (`source: cloudwatch-alarm`)

## Main workflow (AO)

Happy path (do not reorder):

Manual **or** SQS webhook → Gather Host Evidence → Bedrock Plan Remediation (agentic + AAP MCP `job_management` list/read tools only; does **not** launch JTs) → Open OpenFlake Incident (includes AI plan) → Approve Remediation

- **Approved** → Run Recommended JT (`Bedrock Demo - Apply Nginx Golden Config`) → Validate Service Healthy → Bedrock Close Summary → Close OpenFlake
- **Rejected** → Bedrock Rejection Note → Update OpenFlake (work note only; no host changes)

Inject-fault stays outside this canvas.

Exact JT names the agent must see:

| JT name | Playbook (upstream) |
|---|---|
| Bedrock Demo - Gather Host Evidence | `playbooks/gather_host_evidence.yml` |
| Bedrock Demo - Open OpenFlake Incident | `playbooks/openflake_open_incident.yml` |
| Bedrock Demo - Update OpenFlake Incident | `playbooks/openflake_update_incident.yml` |
| Bedrock Demo - Apply Nginx Golden Config | `playbooks/nginx_golden_config.yml` |
| Bedrock Demo - Validate Service Healthy | `playbooks/validate_service_healthy.yml` |

## Credentials

| Credential | Role |
|---|---|
| AWS | SQS + Bedrock invoke |
| APD Machine Credential | Host JTs on aws-rhel10 |
| OpenFlake | Incident open / update / close |
| APD AAP Token (AO) | Every `aap_job_template` node + MCP |
| APD Bedrock (AO) | Both agentic Bedrock nodes |
| Bedrock AI (Controller) | Source for APD Bedrock; filled by Setup Bedrock |

## EDA extras

Rulebook: [`extensions/eda/rulebooks/aws-bedrock-automated-troubleshooting.yml`](../../extensions/eda/rulebooks/aws-bedrock-automated-troubleshooting.yml)

**Setup Bedrock SQS Monitoring** looks up `ao_webhook_url` / client id / secret from Automation Orchestrator (OpenShift Route + **APD Bedrock Webhook**). If AO is not installed, the EDA job fails and tells you to run **Infrastructure ǀ Automation Orchestrator ǀ Install** first.

```yaml
aws_region: us-east-2
bedrock_event_queue_name: aap-bedrock-troubleshooting
ao_webhook_validate_certs: false
```

SQS JSON is `event.body` (not `event.payload`). `requested_action` must be `bedrock_troubleshoot`. `issue_id` must be a **string** (`sqs-<epoch>` from Publish, `cw-<timestamp>` from CloudWatch); a bare unix timestamp is a JSON number and AO returns `TRIGGER_VALIDATION_ERROR`.

CloudWatch Agent watches **nginx process count** (`procstat_lookup_pid_count` in namespace `APD/Nginx`), not raw `error.log` lines. Inject stops nginx, so the alarm goes ALARM; golden-config starts nginx, so the next inject can fire again. `error.log` is still shipped to `/apd/nginx/error` for anyone looking under the covers.

## Related demos

| Demo | Description |
|------|-------------|
| [Deploy Cloud Stack](../../cloud/docs/deploy-cloud-stack.md) | Provides **aws-rhel10** |
| [Automation Orchestrator](./automation-orchestrator.md) | Install / seed / LiteMaaS vs Bedrock |
| [AWS Deploy Shared Services](./shared-services.md) | OpenFlake path |
| [OpenFlake](./openflake.md) | ITSM alone |
