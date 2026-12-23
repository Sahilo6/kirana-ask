# API Gateway HTTP API: a public HTTPS address in front of the function.
# One route, ANY /api/{proxy+}: every /api/... path and method goes to the function unchanged
# (FastAPI decides what exists). Any other path gets a 404 from API Gateway, without a Lambda call.

resource "aws_apigatewayv2_api" "http" {
  name          = "${local.name}-http"
  protocol_type = "HTTP"
}

resource "aws_apigatewayv2_integration" "api" {
  api_id                 = aws_apigatewayv2_api.http.id
  integration_type       = "AWS_PROXY" # pass the whole request through, return the reply as it is
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 30000 # the HTTP API's own upper limit
}

resource "aws_apigatewayv2_route" "api" {
  api_id    = aws_apigatewayv2_api.http.id
  route_key = "ANY /api/{proxy+}"
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

# The $default stage serves the API at its root URL; auto_deploy publishes each change at once.
# Throttling: a model call costs money, so the whole API is held to a few requests a second.
resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.http.id
  name        = "$default"
  auto_deploy = true
  default_route_settings {
    throttling_rate_limit  = 2 # steady requests per second; more get 429 Too Many Requests
    throttling_burst_limit = 5 # a short burst above the steady rate
  }
}

# Lambda's side of the deal: API Gateway (this API only) may invoke the function.
resource "aws_lambda_permission" "api" {
  statement_id  = "AllowThisHttpApi"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http.execution_arn}/*/*"
}
