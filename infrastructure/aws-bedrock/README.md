# AWS Bedrock infrastructure (APD Setup Bedrock)

Piece **#1** of [AWS Bedrock Automated Troubleshooting](../docs/aws-bedrock-automated-troubleshooting.md).
Run once per lab before binding AO Task agent credentials. Do **not** use LiteMaaS for this demo.

## Job templates

| JT name | Playbook | Purpose |
|---|---|---|
| Infrastructure ǀ AWS - Check Cloud Stack (Bedrock) | [`check_cloud_stack.yml`](check_cloud_stack.yml) | Assert **aws-rhel10** is in inventory before Setup Bedrock |
| Infrastructure ǀ AWS - Provision Bedrock Access | [`provision_bedrock_access.yml`](provision_bedrock_access.yml) | Verify Bedrock model list access in the lab account |
| Infrastructure ǀ AWS - Provision Bedrock Inference Endpoint | [`provision_bedrock_inference_endpoint.yml`](provision_bedrock_inference_endpoint.yml) | Start LiteLLM (Podman) on **aws-rhel10** and upsert Controller **Bedrock AI** |
| Infrastructure ǀ AWS - Setup SQS Queue (Bedrock) | [`setup_sqs_queue.yml`](setup_sqs_queue.yml) | Create `aap-bedrock-troubleshooting` |
| Infrastructure ǀ AWS - Setup CloudWatch Nginx Monitoring | [`setup_cloudwatch_nginx.yml`](setup_cloudwatch_nginx.yml) | CloudWatch Agent on **aws-rhel10** + nginx-down alarm → EventBridge → the same SQS queue |
| Infrastructure ǀ Setup Rulebook for Bedrock SQS | [`setup_eda_activation.yml`](setup_eda_activation.yml) | Activate EDA → AO webhook (looks up AO; requires Install) |

Prefer the setup workflows in [`../setup.yml`](../setup.yml):

- **Infrastructure ǀ AWS - Setup Bedrock**
- **Infrastructure ǀ AWS - Setup Bedrock SQS Monitoring**

## What AO needs

After the inference endpoint job finishes, Controller credential **Bedrock AI** holds:

- **api_base_url** — `https://<aws-rhel10 public IP>:4000/v1` (self-signed TLS; AO skips verify)
- **virtual_key** — LiteLLM master key (default `sk-bedrock-demo-key`)
- **model** — default `bedrock-claude` (LiteLLM alias; underlying Bedrock id defaults to `amazon.nova-lite-v1:0`)

Re-run **Infrastructure ǀ Automation Orchestrator ǀ Install** so seed creates AO LLM Provider **APD Bedrock** and injects it on the Bedrock agent steps.

## Notes

- Requires AWS credentials with `bedrock:InvokeModel` in the chosen region.
- Default Bedrock model is Nova Lite (`amazon.nova-lite-v1:0`). That is the RHDP-tested path; Claude 5.5 is an inference profile and is often SCP-denied. Claude 3.5 Sonnet v2 (`anthropic.claude-3-5-sonnet-20241022-v2:0`) reached EOL on 2026-11-13; LiteLLM then returns 404 and AO surfaces it as an LLM streaming error.
- Current Claude models on `bedrock-runtime` are inference profiles (`us.*` / `global.*`). RHDP open-environment SCPs often **explicitly deny** `bedrock:InvokeModel` on `inference-profile/*`. Setup Bedrock **probes Converse** (not just ListFoundationModels) and configures LiteLLM with the first model that actually answers, keeping the LiteLLM alias `bedrock-claude` so AO Install does not need a rename. If every candidate is denied, the job fails with the skip list instead of a green LiteLLM and a fake AO auth error.
- Default limit for the inference endpoint JT is **aws-rhel10** (Deploy Cloud Stack).
- Open TCP 4000 on the host security group if AO workers cannot reach the proxy.
- **Setup Bedrock SQS Monitoring** installs CloudWatch Agent on aws-rhel10 (nginx `procstat` → EventBridge → SQS). Filebeat cannot output to SQS. The agent uses the Controller AWS credential on disk at `/opt/aws/amazon-cloudwatch-agent/etc/aws-credentials` (lab only). EDA still activates if CloudWatch is blocked. Presenters can keep using **Publish Troubleshooting Event** for an on-cue click; the alarm takes about a minute after nginx stops.
