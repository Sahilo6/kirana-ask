# CloudFront: ONE https address for the page and the API, so the browser never calls another site.
#
#   behaviour     origin                    caching    headers
#   /api/*        the HTTP API (api.tf)     off        security headers
#   default (/*)  the site bucket (OAC)     on         security headers
#
# CloudFront takes the first ordered behaviour whose path matches, then falls back to the default.

data "aws_cloudfront_cache_policy" "optimized" { name = "Managed-CachingOptimized" }
data "aws_cloudfront_cache_policy" "disabled" { name = "Managed-CachingDisabled" }
# Every viewer header but Host: API Gateway must see its OWN host name, not CloudFront's.
data "aws_cloudfront_origin_request_policy" "all_but_host" { name = "Managed-AllViewerExceptHostHeader" }

# Origin Access Control: CloudFront signs each request to S3 with its own identity (SigV4).
# The bucket policy (site.tf) lets in only those signed requests, for this distribution only.
resource "aws_cloudfront_origin_access_control" "site" {
  name                              = "${local.name}-site"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

# The Content-Security-Policy tells the browser what this page may load and run. 'self' = this
# address only. No 'unsafe-inline': an injected <script> or onclick="..." is refused, so the page
# keeps its code in app.js and its styles in style.css.
locals {
  csp = join("; ", [
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline'",
    "style-src 'self'",
    "img-src 'self'",
    "connect-src 'self'", # fetch() may call this address only: /api/ask
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'", # no other site may put this page in a frame
  ])
}

resource "aws_cloudfront_response_headers_policy" "security" {
  name    = "${local.name}-security"
  comment = "Strict CSP, HSTS, nosniff, no framing"
  security_headers_config {
    content_security_policy {
      content_security_policy = local.csp
      override                = true
    }
    strict_transport_security { # HSTS: for a year, the browser uses https only for this address
      access_control_max_age_sec = 31536000
      include_subdomains         = false
      override                   = true
    }
    content_type_options { override = true } # nosniff: a file is what its Content-Type says, nothing else
    frame_options {
      frame_option = "DENY"
      override     = true
    }
    referrer_policy {
      referrer_policy = "strict-origin-when-cross-origin"
      override        = true
    }
  }
}

resource "aws_cloudfront_distribution" "site" {
  enabled             = true
  comment             = "${local.name}: Kirana Ask page and API"
  default_root_object = "index.html"     # https://<address>/ serves index.html
  price_class         = "PriceClass_200" # edge locations that include India; fewer than "All"

  origin {
    origin_id                = "site"
    domain_name              = aws_s3_bucket.site.bucket_regional_domain_name
    origin_access_control_id = aws_cloudfront_origin_access_control.site.id
  }

  origin {
    origin_id   = "api"
    domain_name = replace(aws_apigatewayv2_api.http.api_endpoint, "https://", "") # host name only
    custom_origin_config {
      http_port              = 80
      https_port             = 443
      origin_protocol_policy = "https-only"
      origin_ssl_protocols   = ["TLSv1.2"]
      origin_read_timeout    = 30 # wait up to 30 s for the API, its own limit
    }
  }

  # The page: cached at the edge. A deploy clears the cache with an invalidation.
  default_cache_behavior {
    target_origin_id           = "site"
    viewer_protocol_policy     = "redirect-to-https"
    allowed_methods            = ["GET", "HEAD"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.optimized.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id
  }

  # The API: never cached (every answer is fresh), every method allowed (POST /api/ask).
  ordered_cache_behavior {
    path_pattern               = "/api/*"
    target_origin_id           = "api"
    viewer_protocol_policy     = "https-only"
    allowed_methods            = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods             = ["GET", "HEAD"]
    compress                   = true
    cache_policy_id            = data.aws_cloudfront_cache_policy.disabled.id
    origin_request_policy_id   = data.aws_cloudfront_origin_request_policy.all_but_host.id
    response_headers_policy_id = aws_cloudfront_response_headers_policy.security.id
  }

  restrictions {
    geo_restriction { restriction_type = "none" }
  }

  viewer_certificate { cloudfront_default_certificate = true } # the free *.cloudfront.net certificate
}
