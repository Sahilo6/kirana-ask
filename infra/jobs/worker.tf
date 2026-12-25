# The worker: one ZIP Lambda on python3.12. It reads the queue AND runs the workflow's steps.
#
# The ZIP keeps the repo's layout, so "from app import data" works inside Lambda:
#   worker/__init__.py, worker/handler.py      the handler: worker.handler.main
#   app/__init__.py, data.py, check.py, provider.py, jobs.py   stdlib + boto3 only (no FastAPI)
#   data/kirana_sales.csv                      app/data.py reads ../data/kirana_sales.csv
# boto3 is already inside the python3.12 runtime, so the ZIP holds no libraries at all.

locals {
  root = "${path.module}/../.."
  zip_files = [
    "worker/__init__.py", "worker/handler.py",
    "app/__init__.py", "app/data.py", "app/check.py", "app/provider.py", "app/jobs.py",
    "data/kirana_sales.csv",
  ]
}

data "archive_file" "worker" {
  type        = "zip"
  output_path = "${path.module}/.terraform/worker.zip" # inside .terraform/, which git ignores
  dynamic "source" {
    for_each = toset(local.zip_files)
    content {
      content  = file("${local.root}/${source.value}")
      filename = source.value
    }
  }
}

resource "aws_cloudwatch_log_group" "worker" {
  name              = "/aws/lambda/${local.name}-jobs-worker"
  retention_in_days = 14
}

resource "aws_lambda_function" "worker" {
  function_name    = "${local.name}-jobs-worker"
  role             = aws_iam_role.worker.arn
  runtime          = "python3.12"
  handler          = "worker.handler.main"
  filename         = data.archive_file.worker.output_path
  source_code_hash = data.archive_file.worker.output_base64sha256
  timeout          = 30 # seconds; three short model calls fit easily
  memory_size      = 256
  environment {
    variables = {
      ENV_NAME          = var.env
      PROVIDER          = "bedrock"
      MODEL_ID          = var.model_id
      STATE_MACHINE_ARN = local.state_machine_arn
    }
  }
  depends_on = [aws_cloudwatch_log_group.worker]
}

# SQS -> worker, one message per call. A failed record goes back on the queue, not the whole batch.
resource "aws_lambda_event_source_mapping" "jobs" {
  event_source_arn        = aws_sqs_queue.jobs.arn
  function_name           = aws_lambda_function.worker.arn
  batch_size              = 1
  function_response_types = ["ReportBatchItemFailures"]
  depends_on              = [aws_iam_role_policy.worker] # AWS checks the role can read the queue
}

# --- the worker's role: only what it needs ------------------------------------------------------

data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "worker" {
  name               = "${local.name}-jobs-worker"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

data "aws_iam_policy_document" "worker" {
  statement {
    sid       = "ReadTheQueue"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage", "sqs:GetQueueAttributes"]
    resources = [aws_sqs_queue.jobs.arn]
  }
  statement {
    sid       = "TheJobRows"
    actions   = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"]
    resources = [aws_dynamodb_table.jobs.arn]
  }
  statement {
    sid       = "StartTheWorkflow"
    actions   = ["states:StartExecution"]
    resources = [local.state_machine_arn]
  }
  statement {
    sid     = "OneModel"
    actions = ["bedrock:InvokeModel"] # the Converse API is allowed by bedrock:InvokeModel
    resources = [
      "arn:aws:bedrock:*::foundation-model/${local.base_model_id}",
      "arn:aws:bedrock:${var.region}:${local.account_id}:inference-profile/${var.model_id}",
    ]
  }
  statement {
    sid       = "ItsOwnLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.worker.arn}:*"]
  }
}

resource "aws_iam_role_policy" "worker" {
  name   = "jobs-worker"
  role   = aws_iam_role.worker.id
  policy = data.aws_iam_policy_document.worker.json
}
