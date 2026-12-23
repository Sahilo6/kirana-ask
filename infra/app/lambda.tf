# The API function: the Kirana Ask image from ECR, run by Lambda.
# Inside the image the Lambda Web Adapter turns each Lambda call into a plain HTTP request to
# uvicorn on port 8080, so the code is an ordinary FastAPI app with no Lambda handler.

# Made BEFORE the function, with a retention. Otherwise Lambda makes the group itself, keeps logs
# forever, and the next apply fails because the group "already exists".
resource "aws_cloudwatch_log_group" "api" {
  name              = "/aws/lambda/${local.name}-api"
  retention_in_days = 14
}

# Who may wear the role: the Lambda service, nobody else.
data "aws_iam_policy_document" "lambda_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "api" {
  name               = "${local.name}-api"
  assume_role_policy = data.aws_iam_policy_document.lambda_assume.json
}

# What the function may do: exactly two things. Least privilege: if the code is ever tricked,
# this is all it can reach.
data "aws_iam_policy_document" "api" {
  statement {
    sid       = "WriteItsOwnLogs"
    actions   = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = ["${aws_cloudwatch_log_group.api.arn}:*"]
  }
  statement {
    sid       = "CallOneModel" # the Converse API is authorised as InvokeModel
    actions   = ["bedrock:InvokeModel"]
    resources = ["arn:aws:bedrock:ap-south-1::foundation-model/${var.model_id}"]
  }
}

resource "aws_iam_role_policy" "api" {
  name   = "least-privilege"
  role   = aws_iam_role.api.id
  policy = data.aws_iam_policy_document.api.json
}

resource "aws_lambda_function" "api" {
  function_name = "${local.name}-api"
  role          = aws_iam_role.api.arn
  package_type  = "Image"
  image_uri     = var.image_uri # pinned by digest (variables.tf)
  architectures = ["x86_64"]    # the image is built on an x86_64 machine (codespace, GitHub runner)
  memory_size   = 512
  timeout       = 30 # seconds; API Gateway gives up at 30 s anyway

  environment {
    variables = {
      ENV_NAME = var.env
      PROVIDER = "bedrock"
      MODEL_ID = var.model_id
      # AWS_REGION is not set here: Lambda sets it itself, and refuses it as a "reserved" name.
    }
  }

  depends_on = [aws_cloudwatch_log_group.api, aws_iam_role_policy.api]
}
