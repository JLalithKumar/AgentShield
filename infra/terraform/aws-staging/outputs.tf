output "cloudfront_domain" {
  description = "Primary HTTPS entry domain for AgentShield frontend and /api/*."
  value       = "https://${aws_cloudfront_distribution.main.domain_name}"
}

output "cloudfront_distribution_id" {
  description = "CloudFront distribution ID for cache invalidation after S3 frontend sync."
  value       = aws_cloudfront_distribution.main.id
}

output "frontend_s3_bucket" {
  description = "Private S3 bucket hosting frontend static build assets."
  value       = aws_s3_bucket.frontend.id
}

output "ecr_repository_url" {
  description = "Immutable Amazon ECR repository URL for backend images."
  value       = aws_ecr_repository.backend.repository_url
}

output "ecs_cluster_name" {
  description = "ECS Fargate cluster name."
  value       = aws_ecs_cluster.main.name
}

output "ecs_service_name" {
  description = "ECS Fargate backend service name."
  value       = aws_ecs_service.backend.name
}

output "internal_alb_dns_name" {
  description = "Internal ALB DNS name (not directly reachable from public internet)."
  value       = aws_lb.backend.dns_name
}

output "rds_endpoint" {
  description = "Private RDS PostgreSQL host:port endpoint inside private subnets."
  value       = aws_db_instance.postgres.endpoint
}

output "groq_api_key_secret_arn" {
  description = "Secrets Manager ARN where operator injects GROQ_API_KEY out-of-band."
  value       = aws_secretsmanager_secret.groq_api_key.arn
}

output "database_url_secret_arn" {
  description = "Secrets Manager ARN storing RDS PostgreSQL TLS connection string."
  value       = aws_secretsmanager_secret.database_url.arn
}

output "receipt_signing_secret_arn" {
  description = "Secrets Manager ARN storing stable HMAC-SHA256 receipt signing key."
  value       = aws_secretsmanager_secret.receipt_signing_secret.arn
}

output "release_approver_binding_secret_arn" {
  description = "Secrets Manager ARN storing out-of-band release approver emails and identity hashes."
  value       = aws_secretsmanager_secret.release_approver_binding.arn
}

output "ecs_desired_count" {
  description = "Configured backend ECS Fargate task count (0 during bootstrap, 1 when activated)."
  value       = aws_ecs_service.backend.desired_count
}
