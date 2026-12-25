# The page's files: a PRIVATE bucket. Nobody reads it directly; only this environment's
# CloudFront distribution may, through Origin Access Control (cdn.tf).
# The files themselves are uploaded by the deploy workflow (aws s3 sync site/), not by Terraform.

resource "aws_s3_bucket" "site" {
  bucket        = "${local.name}-site-${local.account_id}"
  force_destroy = true # destroy empties it first; the files are rebuilt from git on every deploy
}

resource "aws_s3_bucket_public_access_block" "site" {
  bucket                  = aws_s3_bucket.site.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_ownership_controls" "site" {
  bucket = aws_s3_bucket.site.id
  rule { object_ownership = "BucketOwnerEnforced" }
}

# The one reader: the CloudFront service, and only when acting for THIS distribution.
data "aws_iam_policy_document" "site" {
  statement {
    sid       = "CloudFrontReadsForThisDistributionOnly"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.site.arn}/*"]
    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.site.arn]
    }
  }
}

resource "aws_s3_bucket_policy" "site" {
  bucket     = aws_s3_bucket.site.id
  policy     = data.aws_iam_policy_document.site.json
  depends_on = [aws_s3_bucket_public_access_block.site]
}
