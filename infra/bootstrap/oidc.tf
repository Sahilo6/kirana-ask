# GitHub OIDC: a workflow logs in to AWS with a short-lived token, never a stored key.
# GitHub signs a token that says which repository and which branch (or environment) the job runs
# for. AWS checks the signature and two claims (aud, sub), then hands out one-hour credentials for
# ONE role: kirana-deploy.

locals {
  github_url = "https://token.actions.githubusercontent.com"
  owner      = split("/", var.github_repo)[0]
  repo       = split("/", var.github_repo)[1]
  # The repository part of the token's "sub" claim (see variables.tf for the two formats).
  repo_subject = (var.github_repo_id == "" ? "repo:${var.github_repo}"
  : "repo:${local.owner}@${var.github_owner_id}/${local.repo}@${var.github_repo_id}")
  # The ONLY two subjects that may take the role on:
  #   ...:ref:refs/heads/main    deploy.yml (a job on main, no environment): dev
  #   ...:environment:prod       promote.yml (a job in the "prod" environment, after a reviewer): prod
  # A job that names an environment gets the environment form, never the branch form.
  subjects = ["${local.repo_subject}:ref:refs/heads/main", "${local.repo_subject}:environment:prod"]
  oidc_arn = (var.create_oidc_provider ? aws_iam_openid_connect_provider.github[0].arn
  : data.aws_iam_openid_connect_provider.github[0].arn)
  # Names the deploy role may touch. kirana-deploy itself is NOT in them: it cannot change itself.
  envs = ["kirana-dev", "kirana-prod"]
}

resource "aws_iam_openid_connect_provider" "github" {
  count          = var.create_oidc_provider ? 1 : 0
  url            = local.github_url
  client_id_list = ["sts.amazonaws.com"] # the "aud" claim configure-aws-credentials asks for
  # No thumbprint: AWS trusts GitHub's certificate authority itself.
}

data "aws_iam_openid_connect_provider" "github" {
  count = var.create_oidc_provider ? 0 : 1
  url   = local.github_url
}

data "aws_iam_policy_document" "trust" {
  statement {
    actions = ["sts:AssumeRoleWithWebIdentity"]
    principals {
      type        = "Federated"
      identifiers = [local.oidc_arn]
    }
    condition {
      test     = "StringEquals"
      variable = "token.actions.githubusercontent.com:aud"
      values   = ["sts.amazonaws.com"]
    }
    condition {
      test     = "StringEquals" # exact match: no other repo, branch, fork or pull request
      variable = "token.actions.githubusercontent.com:sub"
      values   = local.subjects
    }
  }
}

resource "aws_iam_role" "deploy" {
  name                 = "kirana-deploy"
  description          = "GitHub Actions deploys of Kirana Ask (dev on main, prod in the prod environment)."
  assume_role_policy   = data.aws_iam_policy_document.trust.json
  max_session_duration = 3600 # one hour, then the credentials are useless
}

# What a deploy may do: only kirana-dev-* / kirana-prod-* things, the state files and the image store.
# Known gap, kept small on purpose: the role may write an inline policy on a kirana-dev-* role, so a
# bad commit could widen that role. The reference closes it with a permissions boundary
# (agentic-reporting/infra/bootstrap/boundary.json.tftpl): a ceiling every app role must wear.
data "aws_iam_policy_document" "deploy" {
  statement {
    sid       = "StateList"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.state.arn]
  }
  statement {
    sid       = "StateFiles"
    actions   = ["s3:GetObject", "s3:PutObject"]
    resources = ["${aws_s3_bucket.state.arn}/kirana/*"]
  }
  statement {
    sid       = "StateLockFiles" # the lock file is deleted when an apply ends; nothing else may be
    actions   = ["s3:DeleteObject"]
    resources = ["${aws_s3_bucket.state.arn}/kirana/*.tflock"]
  }
  statement {
    sid       = "SiteBuckets"
    actions   = ["s3:*"]
    resources = flatten([for e in local.envs : ["arn:aws:s3:::${e}-*", "arn:aws:s3:::${e}-*/*"]])
  }
  statement {
    sid       = "Functions"
    actions   = ["lambda:*"]
    resources = [for e in local.envs : "arn:aws:lambda:${var.region}:${local.account_id}:function:${e}-*"]
  }
  statement {
    sid       = "LogGroups"
    actions   = ["logs:*"]
    resources = [for e in local.envs : "arn:aws:logs:${var.region}:${local.account_id}:log-group:/aws/lambda/${e}-*"]
  }
  statement {
    sid       = "ListLogGroups" # a read with no single resource to name
    actions   = ["logs:DescribeLogGroups"]
    resources = ["arn:aws:logs:${var.region}:${local.account_id}:log-group:*"]
  }
  statement {
    sid = "AppRoles"
    actions = [
      "iam:GetRole", "iam:CreateRole", "iam:DeleteRole", "iam:UpdateRole", "iam:UpdateAssumeRolePolicy",
      "iam:TagRole", "iam:UntagRole", "iam:ListRoleTags",
      "iam:GetRolePolicy", "iam:PutRolePolicy", "iam:DeleteRolePolicy", "iam:ListRolePolicies",
      "iam:ListAttachedRolePolicies", "iam:ListInstanceProfilesForRole",
    ]
    resources = [for e in local.envs : "arn:aws:iam::${local.account_id}:role/${e}-*"]
  }
  statement {
    sid       = "PassAppRolesToLambdaOnly"
    actions   = ["iam:PassRole"]
    resources = [for e in local.envs : "arn:aws:iam::${local.account_id}:role/${e}-*"]
    condition {
      test     = "StringEquals"
      variable = "iam:PassedToService"
      values   = ["lambda.amazonaws.com"]
    }
  }
  statement {
    sid       = "EcrLogin" # docker login: this call has no resource to name
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }
  statement {
    sid = "PushAndReadTheOneImageStore" # push and read; never delete the repository
    actions = [
      "ecr:BatchCheckLayerAvailability", "ecr:InitiateLayerUpload", "ecr:UploadLayerPart",
      "ecr:CompleteLayerUpload", "ecr:PutImage", "ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer",
      "ecr:DescribeImages", "ecr:DescribeRepositories", "ecr:GetRepositoryPolicy",
    ]
    resources = [aws_ecr_repository.app.arn]
  }
  # An HTTP API and a distribution get random ids, so they can be fenced only by their tag. The role
  # may change and delete tagged ones, never create one: a role that sets tags at creation could also
  # tag someone else's resource and take it over. You create each environment once, by hand.
  statement {
    sid       = "TaggedHttpApisOnly"
    actions   = ["apigateway:GET", "apigateway:POST", "apigateway:PUT", "apigateway:PATCH", "apigateway:DELETE"]
    resources = ["arn:aws:apigateway:${var.region}::/apis/*"]
    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/project"
      values   = ["kirana-lab"]
    }
  }
  statement {
    sid = "TaggedDistributionsOnly"
    actions = [
      "cloudfront:GetDistribution", "cloudfront:GetDistributionConfig", "cloudfront:UpdateDistribution",
      "cloudfront:DeleteDistribution", "cloudfront:CreateInvalidation", "cloudfront:GetInvalidation",
      "cloudfront:ListTagsForResource",
    ]
    resources = ["arn:aws:cloudfront::${local.account_id}:distribution/*"]
    condition {
      test     = "StringEquals"
      variable = "aws:ResourceTag/project"
      values   = ["kirana-lab"]
    }
  }
  statement {
    sid = "ReadCloudFrontSettings" # reads with no single resource to name
    actions = [
      "cloudfront:ListCachePolicies", "cloudfront:GetCachePolicy",
      "cloudfront:ListOriginRequestPolicies", "cloudfront:GetOriginRequestPolicy",
      "cloudfront:ListResponseHeadersPolicies", "cloudfront:GetResponseHeadersPolicy",
      "cloudfront:GetResponseHeadersPolicyConfig", "cloudfront:GetOriginAccessControl",
    ]
    resources = ["*"]
  }
  statement {
    sid = "ChangeTheSecurityHeaders" # a CSP change in cdn.tf must reach dev and prod
    actions = [
      "cloudfront:CreateResponseHeadersPolicy", "cloudfront:UpdateResponseHeadersPolicy",
      "cloudfront:DeleteResponseHeadersPolicy",
    ]
    resources = ["arn:aws:cloudfront::${local.account_id}:response-headers-policy/*"]
  }
  # Deny always wins over Allow.
  statement {
    sid         = "DenyOtherRegions" # IAM, STS and CloudFront are global, so they are let through
    effect      = "Deny"
    not_actions = ["iam:*", "sts:*", "cloudfront:*"]
    resources   = ["*"]
    condition {
      test     = "StringNotEquals"
      variable = "aws:RequestedRegion"
      values   = [var.region]
    }
  }
  statement {
    sid       = "DenyManagedPoliciesAndTagChanges" # tags are the fence for APIs and distributions
    effect    = "Deny"
    actions   = ["iam:AttachRolePolicy", "cloudfront:TagResource", "cloudfront:UntagResource"]
    resources = ["*"]
  }
  statement {
    sid       = "DenyApiTagChanges"
    effect    = "Deny"
    actions   = ["apigateway:POST", "apigateway:PUT", "apigateway:PATCH", "apigateway:DELETE"]
    resources = ["arn:aws:apigateway:${var.region}::/tags/*"]
  }
}

resource "aws_iam_role_policy" "deploy" {
  name   = "kirana-deploy"
  role   = aws_iam_role.deploy.id
  policy = data.aws_iam_policy_document.deploy.json
}
