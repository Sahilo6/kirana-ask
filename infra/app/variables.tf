variable "env" {
  description = "Which environment this apply is for: dev or prod."
  type        = string
  validation {
    condition     = contains(["dev", "prod"], var.env)
    error_message = "env must be dev or prod."
  }
}

variable "image_uri" {
  description = "The image, pinned by digest: <account>.dkr.ecr.ap-south-1.amazonaws.com/kirana-app@sha256:<64 hex>"
  type        = string
  validation {
    # A digest, never a tag: the digest is the image's fingerprint, so dev and prod provably run the same bytes.
    condition     = can(regex("^[0-9]{12}\\.dkr\\.ecr\\.ap-south-1\\.amazonaws\\.com/kirana-app@sha256:[0-9a-f]{64}$", var.image_uri))
    error_message = "image_uri must be the kirana-app image in ap-south-1, pinned by @sha256:<digest>."
  }
}

variable "model_id" {
  description = "The one Bedrock model the API may call (an in-Region model id)."
  type        = string
  default     = "google.gemma-3-12b-it"
}
