variable "region" {
  description = "The one Region everything runs in: Mumbai."
  type        = string
  default     = "ap-south-1"
}

variable "github_repo" {
  description = "Your repository as OWNER/NAME, for example sahil-example/kirana-ask."
  type        = string
  validation {
    condition     = can(regex("^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$", var.github_repo))
    error_message = "github_repo must look like OWNER/NAME, with no spaces and no wildcards."
  }
}

# Repositories made after 15 July 2026 send an "immutable" subject that also carries numeric ids:
#   repo:OWNER@OWNER_ID/NAME@REPO_ID:ref:refs/heads/main
# Get the two ids with:  gh api repos/OWNER/NAME --jq '"\(.owner.id) \(.id)"'
# Leave both empty only for an older repository (subject repo:OWNER/NAME:...).
variable "github_owner_id" {
  description = "Numeric id of the repository's owner (gh api repos/OWNER/NAME --jq .owner.id)."
  type        = string
  default     = ""
}

variable "github_repo_id" {
  description = "Numeric id of the repository (gh api repos/OWNER/NAME --jq .id)."
  type        = string
  default     = ""
}

variable "create_oidc_provider" {
  description = <<-EOT
    true: make GitHub's OIDC provider here. false: the account already has one (an account may hold
    only one per address); use it. Check: aws iam list-open-id-connect-providers
  EOT
  type        = bool
  default     = true
}
