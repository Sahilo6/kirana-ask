# Lab P6: work that takes time. Its OWN small stack, with its own state file.
#
#   POST /api/jobs (the API Lambda) --SendMessage--> SQS kirana-<env>-jobs --(3 failed tries)--> DLQ
#                                                        |                                         |
#   EventBridge Scheduler, 1st of the month ------------>+                      CloudWatch alarm: DLQ > 0
#                                                        v
#                                     worker Lambda (ZIP) --StartExecution, name = job id-->
#                                     Step Functions kirana-<env>-report: Compute -> Write -> Check
#                                         -> Save | SaveCodeLines; any error -> MarkFailed
#                                     every step updates DynamoDB kirana-<env>-jobs (conditional writes)
#
# Apply it after the app stack (it needs the API's role, kirana-<env>-api).

terraform {
  required_version = ">= 1.11" # use_lockfile below, as in the app stack
  required_providers {
    aws     = { source = "hashicorp/aws", version = "~> 6.0" }
    archive = { source = "hashicorp/archive", version = "~> 2.7" }
  }
  # The bootstrap's state bucket. bucket and key are given at init (a partial configuration):
  #   -backend-config="bucket=kirana-tfstate-<account>" -backend-config="key=kirana/dev/jobs.tfstate"
  # Its own key: this stack can be applied and destroyed without touching the app stack.
  backend "s3" {
    region       = "ap-south-1"
    encrypt      = true
    use_lockfile = true
  }
}

provider "aws" {
  region = var.region
  default_tags {
    tags = { project = "kirana-lab", env = var.env, stack = "jobs" }
  }
}

variable "env" {
  type        = string
  description = "dev or prod"
  validation {
    condition     = contains(["dev", "prod"], var.env)
    error_message = "env must be dev or prod."
  }
}

variable "model_id" {
  type        = string
  description = "The Bedrock model that writes the note's sentences."
  default     = "google.gemma-3-12b-it"
}

variable "region" {
  type    = string
  default = "ap-south-1"
}

data "aws_caller_identity" "me" {}

locals {
  name       = "kirana-${var.env}"
  account_id = data.aws_caller_identity.me.account_id
  # Written as a string, not read from the resource: the worker needs this ARN and the state
  # machine needs the worker's ARN. Referencing both ways would be a loop Terraform refuses.
  state_machine_arn = "arn:aws:states:${var.region}:${local.account_id}:stateMachine:${local.name}-report"
  # "apac.amazon.nova-lite-v1:0" is a profile for "amazon.nova-lite-v1:0"; plain ids stay as they are.
  base_model_id = replace(var.model_id, "/^(apac|us|eu|global)\\./", "")
}

output "queue_url" { value = aws_sqs_queue.jobs.url }
output "dlq_url" { value = aws_sqs_queue.dlq.url }
output "table_name" { value = aws_dynamodb_table.jobs.name }
output "state_machine_arn" { value = aws_sfn_state_machine.report.arn }
output "worker_name" { value = aws_lambda_function.worker.function_name }
