# The app stack: ONE set of files, applied twice, once per environment.
#
#   browser --> CloudFront --+-- /*      --> S3 bucket kirana-<env>-site-<account> (private, OAC)
#               (cdn.tf)     +-- /api/*  --> API Gateway kirana-<env>-http (api.tf)
#                                              --> Lambda kirana-<env>-api (lambda.tf, image from ECR)
#                                                    --> Bedrock (one model) and its own log group
#
# Nothing here runs when nobody asks: no servers, no load balancer. Idle, it costs about nothing.
#
# State lives in S3 (the bucket the bootstrap made), one key per environment, given at init:
#   terraform init -reconfigure -backend-config="bucket=kirana-tfstate-<account>" \
#                               -backend-config="key=kirana/dev/terraform.tfstate"
#   terraform apply -var env=dev -var image_uri=<account>.dkr.ecr.ap-south-1.amazonaws.com/kirana-app@sha256:...
# For prod: the key kirana/prod/terraform.tfstate and -var env=prod. -reconfigure matters when you
# switch: without it, Terraform asks to copy one environment's state into the other's key.
terraform {
  required_version = ">= 1.11" # use_lockfile below: state locking with a file in S3

  backend "s3" {
    region       = "ap-south-1"
    encrypt      = true
    use_lockfile = true # a <key>.tflock file next to the state; a second apply waits
    # bucket and key: given at init (a "partial configuration"), so dev and prod share these files
  }

  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }
  }
}

provider "aws" {
  region = "ap-south-1"
  default_tags {
    tags = {
      project = "kirana-lab" # the deploy role may change only tagged APIs and distributions
      env     = var.env
      stack   = "app"
    }
  }
}

data "aws_caller_identity" "me" {}

locals {
  name       = "kirana-${var.env}" # every name starts with this: kirana-dev-api, kirana-prod-http, ...
  account_id = data.aws_caller_identity.me.account_id
}
