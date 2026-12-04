data "aws_caller_identity" "current" {}

resource "aws_s3_bucket" "frontend" {
  bucket = "${local.name_prefix}-frontend-${data.aws_caller_identity.current.account_id}"

  tags = {
    Name = "${local.name_prefix}-frontend-bucket"
  }
}

resource "aws_s3_bucket_public_access_block" "frontend" {
  bucket = aws_s3_bucket.frontend.id

  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "frontend" {
  bucket = aws_s3_bucket.frontend.id

  rule {
    apply_server_side_encryption_by_default {
      sse_algorithm = "AES256"
    }
  }
}

resource "aws_s3_bucket_versioning" "frontend" {
  bucket = aws_s3_bucket.frontend.id

  versioning_configuration {
    status = "Enabled"
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "frontend" {
  bucket = aws_s3_bucket.frontend.id

  rule {
    id     = "expire-noncurrent-frontend-assets"
    status = "Enabled"

    noncurrent_version_expiration {
      noncurrent_days = 30
    }
  }
}

resource "aws_cloudfront_origin_access_control" "frontend" {
  name                              = "${local.name_prefix}-frontend-oac"
  description                       = "Origin Access Control for private AgentShield S3 frontend bucket"
  origin_access_control_origin_type = "s3"
  signing_behavior                  = "always"
  signing_protocol                  = "sigv4"
}

resource "aws_cloudfront_vpc_origin" "backend" {
  vpc_origin_endpoint_config {
    name                   = "${local.name_prefix}-alb-vpc-origin"
    arn                    = aws_lb.backend.arn
    http_port              = 80
    https_port             = 443
    origin_protocol_policy = "http-only"

    origin_ssl_protocols {
      items    = ["TLSv1.2"]
      quantity = 1
    }
  }

  tags = {
    Name = "${local.name_prefix}-alb-vpc-origin"
  }

  depends_on = [
    aws_internet_gateway.main,
    aws_lb_listener.backend_http
  ]
}

# Documented AWS CloudFront VPC Origin bootstrap mechanism: look up the service-managed SG
# only after CloudFront initializes its VPC Origin ENIs, then restrict ALB ingress strictly to it.
data "aws_security_group" "cloudfront_vpc_origin" {
  filter {
    name   = "group-name"
    values = ["CloudFront-VPCOrigins-Service-SG"]
  }

  filter {
    name   = "vpc-id"
    values = [aws_vpc.main.id]
  }

  depends_on = [aws_cloudfront_vpc_origin.backend]
}

resource "aws_vpc_security_group_ingress_rule" "alb_from_cloudfront_vpc_origin" {
  security_group_id            = aws_security_group.alb.id
  description                  = "HTTP strictly from CloudFront-VPCOrigins-Service-SG"
  ip_protocol                  = "tcp"
  from_port                    = 80
  to_port                      = 80
  referenced_security_group_id = data.aws_security_group.cloudfront_vpc_origin.id
}

# Rewrites extensionless SPA routes on the S3 frontend behavior ONLY (never alters /api/*, /health, or error codes).
resource "aws_cloudfront_function" "spa_routing" {
  name    = "${local.name_prefix}-spa-rewrite"
  runtime = "cloudfront-js-2.0"
  comment = "Rewrite extensionless client-side SPA routes to /index.html on frontend S3 behavior only"
  publish = true

  code = <<-EOF
    function handler(event) {
      var request = event.request;
      var uri = request.uri || "/";
      if (uri === "/" || uri.endsWith("/") || uri.indexOf(".") === -1) {
        request.uri = "/index.html";
      }
      return request;
    }
  EOF
}

locals {
  cf_caching_optimized_policy_id   = "658327ea-f89d-4fab-a63d-7e88639e58f6"
  cf_caching_disabled_policy_id    = "4135ea2d-6df8-44a3-9df3-4b5a84be39ad"
  cf_all_viewer_except_host_policy = "b689b0a8-53d0-40ab-baf2-68738e2966ac"
  s3_origin_id                     = "s3-frontend"
  vpc_alb_origin_id                = "vpc-internal-alb"
}

resource "aws_cloudfront_distribution" "main" {
  enabled             = true
  is_ipv6_enabled     = true
  comment             = "AgentShield Staging Distribution (Private S3 OAC + Internal ALB VPC Origin)"
  default_root_object = "index.html"
  price_class         = var.cloudfront_price_class

  origin {
    domain_name              = aws_s3_bucket.frontend.bucket_regional_domain_name
    origin_id                = local.s3_origin_id
    origin_access_control_id = aws_cloudfront_origin_access_control.frontend.id
  }

  origin {
    domain_name = aws_lb.backend.dns_name
    origin_id   = local.vpc_alb_origin_id

    vpc_origin_config {
      vpc_origin_id            = aws_cloudfront_vpc_origin.backend.id
      origin_keepalive_timeout = 60
      origin_read_timeout      = 60
    }
  }

  # SPA entry document & root static routes: edge caching disabled so updated /assets/* hashes take effect immediately,
  # while SPA rewrite sends extensionless client routes strictly to S3 /index.html.
  default_cache_behavior {
    target_origin_id       = local.s3_origin_id
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD", "OPTIONS"]
    cached_methods         = ["GET", "HEAD"]
    compress               = true
    cache_policy_id        = local.cf_caching_disabled_policy_id

    function_association {
      event_type   = "viewer-request"
      function_arn = aws_cloudfront_function.spa_routing.arn
    }
  }

  # Hashed Vite frontend bundles (/assets/*): long-lived immutable edge caching with zero SPA rewrite.
  ordered_cache_behavior {
    path_pattern           = "/assets/*"
    target_origin_id       = local.s3_origin_id
    viewer_protocol_policy = "redirect-to-https"
    allowed_methods        = ["GET", "HEAD", "OPTIONS"]
    cached_methods         = ["GET", "HEAD"]
    compress               = true
    cache_policy_id        = local.cf_caching_optimized_policy_id
  }

  # Authenticated & dynamic API behavior: caching strictly disabled, cookies + CSRF headers preserved.
  ordered_cache_behavior {
    path_pattern             = "/api/*"
    target_origin_id         = local.vpc_alb_origin_id
    viewer_protocol_policy   = "redirect-to-https"
    allowed_methods          = ["GET", "HEAD", "OPTIONS", "PUT", "POST", "PATCH", "DELETE"]
    cached_methods           = ["GET", "HEAD"]
    compress                 = true
    cache_policy_id          = local.cf_caching_disabled_policy_id
    origin_request_policy_id = local.cf_all_viewer_except_host_policy
  }

  ordered_cache_behavior {
    path_pattern             = "/health"
    target_origin_id         = local.vpc_alb_origin_id
    viewer_protocol_policy   = "redirect-to-https"
    allowed_methods          = ["GET", "HEAD"]
    cached_methods           = ["GET", "HEAD"]
    cache_policy_id          = local.cf_caching_disabled_policy_id
    origin_request_policy_id = local.cf_all_viewer_except_host_policy
  }

  ordered_cache_behavior {
    path_pattern             = "/ready"
    target_origin_id         = local.vpc_alb_origin_id
    viewer_protocol_policy   = "redirect-to-https"
    allowed_methods          = ["GET", "HEAD"]
    cached_methods           = ["GET", "HEAD"]
    cache_policy_id          = local.cf_caching_disabled_policy_id
    origin_request_policy_id = local.cf_all_viewer_except_host_policy
  }

  restrictions {
    geo_restriction {
      restriction_type = "none"
    }
  }

  viewer_certificate {
    cloudfront_default_certificate = true
  }

  tags = {
    Name = "${local.name_prefix}-cloudfront"
  }
}

data "aws_iam_policy_document" "frontend_oac" {
  statement {
    sid       = "AllowCloudFrontServicePrincipalReadOnly"
    effect    = "Allow"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.frontend.arn}/*"]

    principals {
      type        = "Service"
      identifiers = ["cloudfront.amazonaws.com"]
    }

    condition {
      test     = "StringEquals"
      variable = "AWS:SourceArn"
      values   = [aws_cloudfront_distribution.main.arn]
    }
  }
}

resource "aws_s3_bucket_policy" "frontend_oac" {
  bucket = aws_s3_bucket.frontend.id
  policy = data.aws_iam_policy_document.frontend_oac.json
}
