# The bootstrap stack: applied ONCE, by you, from your codespace, with your SSO profile.
# It makes what GitHub Actions needs before it can deploy anything:
#   state.tf   the S3 bucket that keeps Terraform's state for dev and prod
#   oidc.tf    GitHub's OIDC provider and the role kirana-deploy (no stored AWS keys)
#   ecr.tf     the image store kirana-app, shared by dev and prod
# Its own state stays LOCAL (terraform.tfstate in this folder, git-ignored): a stack cannot keep
# its state in a bucket it has not made yet. Keep that file; it is the only record of these things.
terraform {
  required_version = ">= 1.11"

  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
}

provider "aws" {
  region = var.region
  # No profile here. Run with AWS_PROFILE=lab in your shell, so the same files work anywhere.
  default_tags {
    tags = {
      project = "kirana-lab" # every resource carries it: the bill and the deploy policy use it
      env     = "shared"     # bootstrap things serve dev and prod
      stack   = "bootstrap"
    }
  }
}

data "aws_caller_identity" "me" {}

locals {
  account_id   = data.aws_caller_identity.me.account_id
  state_bucket = "kirana-tfstate-${local.account_id}" # bucket names are global; the id makes it unique
}
