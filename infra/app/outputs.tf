output "site_url" {
  description = "The one address for the page and the API (Lab P5)."
  value       = "https://${aws_cloudfront_distribution.site.domain_name}"
}

output "api_url" {
  description = "The HTTP API's own address. Try: curl <this>/api/health"
  value       = aws_apigatewayv2_api.http.api_endpoint
}

output "distribution_id" {
  description = "For the cache invalidation after an upload."
  value       = aws_cloudfront_distribution.site.id
}

output "site_bucket" {
  description = "Where the deploy uploads site/."
  value       = aws_s3_bucket.site.bucket
}

output "function_name" {
  value = aws_lambda_function.api.function_name
}

output "log_group" {
  description = "Read it with: aws logs tail <this> --since 15m"
  value       = aws_cloudwatch_log_group.api.name
}
