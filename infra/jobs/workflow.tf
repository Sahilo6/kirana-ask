# The workflow (Step Functions), the monthly schedule (EventBridge Scheduler), and what the
# API's existing role gains so POST /api/jobs can write a row and send a message.

# --- the state machine ---------------------------------------------------------------------------

resource "aws_cloudwatch_log_group" "report" {
  name              = "/aws/vendedlogs/states/${local.name}-report"
  retention_in_days = 14
}

data "aws_iam_policy_document" "states_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["states.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "report" {
  name               = "${local.name}-report-workflow"
  assume_role_policy = data.aws_iam_policy_document.states_assume.json
}

data "aws_iam_policy_document" "report" {
  statement {
    sid       = "CallTheWorker"
    actions   = ["lambda:InvokeFunction"]
    resources = [aws_lambda_function.worker.arn, "${aws_lambda_function.worker.arn}:*"]
  }
  statement {
    sid = "WriteExecutionLogs" # Step Functions log delivery needs these account-wide actions
    actions = [
      "logs:CreateLogDelivery", "logs:GetLogDelivery", "logs:UpdateLogDelivery",
      "logs:DeleteLogDelivery", "logs:ListLogDeliveries", "logs:PutResourcePolicy",
      "logs:DescribeResourcePolicies", "logs:DescribeLogGroups",
    ]
    resources = ["*"]
  }
}

resource "aws_iam_role_policy" "report" {
  name   = "report-workflow"
  role   = aws_iam_role.report.id
  policy = data.aws_iam_policy_document.report.json
}

# STANDARD, not EXPRESS: runs may last up to a year, each run is kept and drawn in the console,
# and an execution name can be used only once (that is what makes a duplicate message harmless).
resource "aws_sfn_state_machine" "report" {
  name     = "${local.name}-report"
  type     = "STANDARD"
  role_arn = aws_iam_role.report.arn
  definition = templatefile("${path.module}/report.asl.json", {
    worker_arn = aws_lambda_function.worker.arn
  })
  logging_configuration {
    log_destination        = "${aws_cloudwatch_log_group.report.arn}:*"
    include_execution_data = false # the note's text stays out of the logs
    level                  = "ERROR"
  }
  depends_on = [aws_iam_role_policy.report]
}

# --- the monthly schedule ------------------------------------------------------------------------

data "aws_iam_policy_document" "scheduler_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["scheduler.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account_id]
    }
  }
}

resource "aws_iam_role" "scheduler" {
  name               = "${local.name}-jobs-scheduler"
  assume_role_policy = data.aws_iam_policy_document.scheduler_assume.json
}

resource "aws_iam_role_policy" "scheduler" {
  name = "send-to-the-queue"
  role = aws_iam_role.scheduler.id
  policy = jsonencode({
    Version   = "2012-10-17"
    Statement = [{ Sid = "SendOnly", Effect = "Allow", Action = "sqs:SendMessage", Resource = aws_sqs_queue.jobs.arn }]
  })
}

# 06:00 India time on the 1st of every month: "write last month's note".
resource "aws_scheduler_schedule" "monthly" {
  name                         = "${local.name}-monthly"
  schedule_expression          = "cron(0 6 1 * ? *)"
  schedule_expression_timezone = "Asia/Kolkata"
  flexible_time_window { mode = "OFF" }
  target {
    arn      = aws_sqs_queue.jobs.arn
    role_arn = aws_iam_role.scheduler.arn
    input    = jsonencode({ month = "previous", source = "schedule" })
  }
}

# --- what the API's role gains ---------------------------------------------------------------------

data "aws_iam_role" "api" {
  name = "${local.name}-api" # made by the app stack (infra/app)
}

resource "aws_iam_role_policy" "api_jobs" {
  name = "jobs"
  role = data.aws_iam_role.api.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Sid = "SendJobs", Effect = "Allow", Action = ["sqs:SendMessage", "sqs:GetQueueUrl"], Resource = aws_sqs_queue.jobs.arn },
      { Sid = "JobRows", Effect = "Allow", Action = ["dynamodb:GetItem", "dynamodb:PutItem", "dynamodb:UpdateItem"], Resource = aws_dynamodb_table.jobs.arn },
    ]
  })
}
