# The queue, its dead-letter queue, the alarm on the dead-letter queue, and the job table.

resource "aws_sqs_queue" "dlq" {
  name                      = "${local.name}-jobs-dlq"
  message_retention_seconds = 1209600 # 14 days, the most SQS allows: time to read what went wrong
}

resource "aws_sqs_queue" "jobs" {
  name = "${local.name}-jobs"
  # While one worker holds a message, nobody else sees it. Must be at least the worker's timeout
  # (30 s), or a slow worker's message would reappear and be handled twice. AWS advises 6 x.
  visibility_timeout_seconds = 180
  message_retention_seconds  = 345600 # 4 days
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn
    maxReceiveCount     = 3 # three failed tries, then the message moves to the DLQ
  })
}

# The DLQ accepts messages only from our own queue.
resource "aws_sqs_queue_redrive_allow_policy" "dlq" {
  queue_url = aws_sqs_queue.dlq.id
  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"
    sourceQueueArns   = [aws_sqs_queue.jobs.arn]
  })
}

# Any message in the DLQ means a job could not even start. A person should look.
resource "aws_cloudwatch_metric_alarm" "dlq_not_empty" {
  alarm_name          = "${local.name}-jobs-dlq-not-empty"
  alarm_description   = "A job message failed 3 times and sits in ${aws_sqs_queue.dlq.name}. Read it, fix, redrive."
  namespace           = "AWS/SQS"
  metric_name         = "ApproximateNumberOfMessagesVisible"
  dimensions          = { QueueName = aws_sqs_queue.dlq.name }
  statistic           = "Maximum"
  period              = 300
  evaluation_periods  = 1
  threshold           = 0
  comparison_operator = "GreaterThanThreshold"
  treat_missing_data  = "notBreaching"
}

# One row per job. On-demand: no capacity to plan, pay per request, nothing while idle.
resource "aws_dynamodb_table" "jobs" {
  name         = "${local.name}-jobs"
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "job_id"
  attribute {
    name = "job_id"
    type = "S"
  }
  point_in_time_recovery { enabled = var.env == "prod" }
}
