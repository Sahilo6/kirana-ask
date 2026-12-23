# ONE image store for both environments. deploy.yml pushes each build once, tagged with its commit;
# dev runs it; promote.yml points prod at the SAME image by its digest (sha256:...). No copy, no rebuild.

resource "aws_ecr_repository" "app" {
  name                 = "kirana-app"
  image_tag_mutability = "IMMUTABLE" # a tag, once pushed, always means the same bytes
  image_scanning_configuration { scan_on_push = true }
}

# Keep the newest 10 images; older ones are deleted. Watch out: if prod still runs an image this rule
# deletes, prod's function stops working (Lambda needs its image). Ten releases is plenty for a lab.
resource "aws_ecr_lifecycle_policy" "app" {
  repository = aws_ecr_repository.app.name
  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "keep the last 10 images"
      selection    = { tagStatus = "any", countType = "imageCountMoreThan", countNumber = 10 }
      action       = { type = "expire" }
    }]
  })
}

# Lambda pulls the image with these two actions. Written here, so Terraform owns the whole policy
# (otherwise Lambda adds the same statement by itself the first time a function uses the image).
data "aws_iam_policy_document" "ecr_pull" {
  statement {
    sid     = "LambdaPullForKiranaFunctions"
    actions = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer"]
    principals {
      type        = "Service"
      identifiers = ["lambda.amazonaws.com"]
    }
    condition {
      test     = "StringLike"
      variable = "aws:sourceArn"
      values   = ["arn:aws:lambda:${var.region}:${local.account_id}:function:kirana-*"]
    }
  }
}

resource "aws_ecr_repository_policy" "app" {
  repository = aws_ecr_repository.app.name
  policy     = data.aws_iam_policy_document.ecr_pull.json
}
