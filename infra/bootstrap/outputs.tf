output "state_bucket" {
  description = "Give it to terraform init: -backend-config=bucket=<this>."
  value       = aws_s3_bucket.state.bucket
}

output "deploy_role_arn" {
  description = "GitHub: Settings -> Secrets and variables -> Actions -> Variables -> AWS_DEPLOY_ROLE_ARN."
  value       = aws_iam_role.deploy.arn
}

output "ecr_repository_url" {
  description = "Where images go: <account>.dkr.ecr.ap-south-1.amazonaws.com/kirana-app"
  value       = aws_ecr_repository.app.repository_url
}

output "trusted_subjects" {
  description = "The only two OIDC subjects that may take kirana-deploy on."
  value       = local.subjects
}
