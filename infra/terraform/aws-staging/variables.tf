variable "aws_region" {
  description = "AWS region for the staging deployment."
  type        = string
  default     = "ap-south-1"
}

variable "project_name" {
  description = "Project prefix for dedicated AWS staging resources."
  type        = string
  default     = "agentshield"
}

variable "environment" {
  description = "Target deployment environment (staging)."
  type        = string
  default     = "staging"
}

variable "release_checkpoint" {
  description = "Release tag or checkpoint tracked on AWS resource tags."
  type        = string
  default     = "v2.0.0-rc.1"
}

variable "vpc_cidr" {
  description = "CIDR block for dedicated AgentShield staging VPC."
  type        = string
  default     = "10.42.0.0/16"
}

variable "public_subnet_cidrs" {
  description = "Public subnets across 2 AZs (used by NAT-free Fargate task outbound egress via IGW)."
  type        = list(string)
  default     = ["10.42.1.0/24", "10.42.2.0/24"]
}

variable "private_subnet_cidrs" {
  description = "Private subnets across 2 AZs (used by internal ALB and private RDS PostgreSQL)."
  type        = list(string)
  default     = ["10.42.11.0/24", "10.42.12.0/24"]
}

variable "backend_image_tag_or_digest" {
  description = "Immutable ECR @sha256 digest (sha256:<64-hex>) required when activating ECS Stage 2 (ecs_desired_count = 1). Leave empty during Stage 1 bootstrap (ecs_desired_count = 0)."
  type        = string
  default     = ""

  validation {
    condition     = var.backend_image_tag_or_digest == "" || can(regex("^sha256:[0-9a-f]{64}$", var.backend_image_tag_or_digest))
    error_message = "backend_image_tag_or_digest must be empty during Stage 1 bootstrap or an immutable sha256:<64-lowercase-hex> digest."
  }
}

variable "ecs_cpu" {
  description = "ECS Fargate CPU units (1024 = 1 vCPU)."
  type        = number
  default     = 1024
}

variable "ecs_memory" {
  description = "ECS Fargate memory in MiB (2048 = 2 GB RAM)."
  type        = number
  default     = 2048
}

variable "ecs_desired_count" {
  description = "Two-stage deployment task count: 0 during Stage 1 infrastructure bootstrap, 1 in Stage 2 after ECR digest push and Groq secret injection."
  type        = number
  default     = 0

  validation {
    condition     = var.ecs_desired_count >= 0 && var.ecs_desired_count <= 1
    error_message = "AgentShield staging backend must run with 0 or 1 task to preserve single-worker semantics."
  }
}

variable "enable_ssm_exec" {
  description = "Allow authorized operators to run interactive ECS Exec (for scripts/provision_release_approver.py against private RDS without SSH/bastions)."
  type        = bool
  default     = true
}

variable "groq_model" {
  description = "Initial Groq cloud inference model candidate."
  type        = string
  default     = "openai/gpt-oss-20b"
}

variable "groq_reasoning_effort" {
  description = "Reasoning effort passed to compatible Groq reasoning models (low, medium, high)."
  type        = string
  default     = "low"
}

variable "rds_instance_class" {
  description = "Cost-conscious AWS RDS PostgreSQL instance class."
  type        = string
  default     = "db.t4g.micro"
}

variable "rds_allocated_storage_gb" {
  description = "Initial encrypted gp3 storage for PostgreSQL in GiB."
  type        = number
  default     = 20
}

variable "rds_max_allocated_storage_gb" {
  description = "Maximum autoscaling storage cap for PostgreSQL in GiB."
  type        = number
  default     = 30
}

variable "rds_backup_retention_days" {
  description = "Automated RDS backup retention window in days."
  type        = number
  default     = 7
}

variable "rds_deletion_protection" {
  description = "Enable RDS deletion protection (must be explicitly set false before intentional teardown)."
  type        = bool
  default     = true
}

variable "rds_skip_final_snapshot" {
  description = "Retain final RDS snapshot on destroy (false enables final snapshot retention)."
  type        = bool
  default     = false
}

variable "cloudwatch_log_retention_days" {
  description = "CloudWatch log retention days for cost control."
  type        = number
  default     = 14
}

variable "cloudfront_price_class" {
  description = "CloudFront edge price class covering ap-south-1 cleanly without unnecessary global tier cost."
  type        = string
  default     = "PriceClass_200"
}

variable "monthly_budget_limit_usd" {
  description = "Monthly AWS Budgets cost alert threshold in USD."
  type        = string
  default     = "40"
}

variable "evaluation_full_job_timeout_seconds" {
  description = "Server-side timeout in seconds for full 32-scenario live evaluations."
  type        = number
  default     = 1200

  validation {
    condition     = var.evaluation_full_job_timeout_seconds >= 60 && var.evaluation_full_job_timeout_seconds <= 1800
    error_message = "evaluation_full_job_timeout_seconds must be between 60 and 1800 seconds."
  }
}

variable "enable_cerebras" {
  description = "Opt-in flag to provision AWS Secrets Manager secret and ECS injection for Cerebras Cloud API."
  type        = bool
  default     = false
}

variable "cerebras_model" {
  description = "Default Cerebras model identifier when enable_cerebras is true."
  type        = string
  default     = "qwen-3.8-27b"
}

variable "budget_alert_emails" {
  description = "Operator email addresses receiving AWS Budgets alert notifications (alerts only, not automatic spending caps)."
  type        = list(string)

  validation {
    condition = (
      length(var.budget_alert_emails) >= 1 &&
      alltrue([for email in var.budget_alert_emails : can(regex("^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$", trimspace(email)))])
    )
    error_message = "Provide at least one valid operator email address in budget_alert_emails for AWS Budgets alert delivery."
  }
}
