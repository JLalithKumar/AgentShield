resource "aws_cloudwatch_log_group" "backend" {
  name              = "/ecs/${local.name_prefix}-backend"
  retention_in_days = var.cloudwatch_log_retention_days

  tags = {
    Name = "${local.name_prefix}-backend-logs"
  }
}

resource "aws_lb" "backend" {
  name                       = "${local.name_prefix}-internal-alb"
  internal                   = true
  load_balancer_type         = "application"
  security_groups            = [aws_security_group.alb.id]
  subnets                    = [for s in aws_subnet.private : s.id]
  drop_invalid_header_fields = true

  tags = {
    Name = "${local.name_prefix}-internal-alb"
  }
}

resource "aws_lb_target_group" "backend" {
  name                 = "${local.name_prefix}-backend-tg"
  port                 = 8000
  protocol             = "HTTP"
  vpc_id               = aws_vpc.main.id
  target_type          = "ip"
  deregistration_delay = 30

  health_check {
    enabled             = true
    path                = "/api/health"
    port                = "traffic-port"
    protocol            = "HTTP"
    matcher             = "200"
    interval            = 30
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
  }

  tags = {
    Name = "${local.name_prefix}-backend-tg"
  }
}

resource "aws_lb_listener" "backend_http" {
  load_balancer_arn = aws_lb.backend.arn
  port              = 80
  protocol          = "HTTP"

  default_action {
    type             = "forward"
    target_group_arn = aws_lb_target_group.backend.arn
  }
}

resource "aws_ecs_cluster" "main" {
  name = "${local.name_prefix}-cluster"

  setting {
    name  = "containerInsights"
    value = "disabled"
  }

  tags = {
    Name = "${local.name_prefix}-cluster"
  }
}

locals {
  backend_image_ref = (
    can(regex("^sha256:[0-9a-f]{64}$", var.backend_image_tag_or_digest))
    ? "${aws_ecr_repository.backend.repository_url}@${var.backend_image_tag_or_digest}"
    : "${aws_ecr_repository.backend.repository_url}:bootstrap-unactivated"
  )
}

# Stage 2 gate: verify pushed @sha256 image digest actually exists in ECR before activating a task.
data "aws_ecr_image" "backend" {
  count           = var.ecs_desired_count > 0 && can(regex("^sha256:[0-9a-f]{64}$", var.backend_image_tag_or_digest)) ? 1 : 0
  repository_name = aws_ecr_repository.backend.name
  image_digest    = var.backend_image_tag_or_digest
}

# Stage 2 gate: ephemeral secret verification ensures AWSCURRENT exists and is non-placeholder without writing secrets to tfstate/plan.
ephemeral "aws_secretsmanager_secret_version" "groq_api_key_active" {
  count     = var.ecs_desired_count > 0 ? 1 : 0
  secret_id = aws_secretsmanager_secret.groq_api_key.id

  lifecycle {
    postcondition {
      condition = (
        length(trimspace(coalesce(self.secret_string, ""))) >= 20 &&
        !startswith(upper(trimspace(coalesce(self.secret_string, ""))), "SET_OUT_OF_BAND") &&
        !startswith(upper(trimspace(coalesce(self.secret_string, ""))), "REPLACE_")
      )
      error_message = "Stage 2 activation blocked: inject a valid GROQ_API_KEY via AWS Secrets Manager before setting ecs_desired_count = 1."
    }
  }
}

ephemeral "aws_secretsmanager_secret_version" "cerebras_api_key_active" {
  count     = var.enable_cerebras && var.ecs_desired_count > 0 ? 1 : 0
  secret_id = aws_secretsmanager_secret.cerebras_api_key[0].id

  lifecycle {
    postcondition {
      condition = (
        length(trimspace(coalesce(self.secret_string, ""))) >= 20 &&
        !startswith(upper(trimspace(coalesce(self.secret_string, ""))), "SET_OUT_OF_BAND") &&
        !startswith(upper(trimspace(coalesce(self.secret_string, ""))), "REPLACE_")
      )
      error_message = "Stage 2 activation blocked: inject a valid CEREBRAS_API_KEY via AWS Secrets Manager before setting ecs_desired_count = 1 with enable_cerebras = true."
    }
  }
}

resource "aws_ecs_task_definition" "backend" {
  family                   = "${local.name_prefix}-backend"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = tostring(var.ecs_cpu)
  memory                   = tostring(var.ecs_memory)
  execution_role_arn       = aws_iam_role.ecs_task_execution.arn
  task_role_arn            = aws_iam_role.ecs_task.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  container_definitions = jsonencode([
    {
      name        = "agentshield-backend"
      image       = local.backend_image_ref
      essential   = true
      stopTimeout = 30
      portMappings = [
        {
          containerPort = 8000
          hostPort      = 8000
          protocol      = "tcp"
        }
      ]
      environment = concat(
        [
          { name = "APP_ENV", value = var.environment },
          { name = "AGENT_DEFAULT_ENVIRONMENT", value = var.environment },
          { name = "ENABLE_LIVE_LLM", value = "true" },
          { name = "AGENTSHIELD_LIVE_LLM", value = "true" },
          { name = "LLM_DEFAULT_PROVIDER", value = "groq" },
          { name = "GROQ_MODEL", value = var.groq_model },
          { name = "GROQ_REASONING_EFFORT", value = var.groq_reasoning_effort },
          { name = "GROQ_MIN_REASONING_TOKENS", value = "1024" },
          { name = "EVALUATION_FULL_JOB_TIMEOUT_SECONDS", value = tostring(var.evaluation_full_job_timeout_seconds) },
          { name = "COOKIE_SECURE", value = "true" },
          { name = "COOKIE_SAMESITE", value = "lax" },
          { name = "TRUST_PROXY_HEADERS", value = "true" },
          { name = "TRUSTED_PROXY_HOSTS", value = join(",", var.private_subnet_cidrs) },
          { name = "DB_SSL_MODE", value = "verify-full" },
          { name = "DB_SSL_ROOT_CERT", value = "/etc/ssl/certs/rds-global-bundle.pem" },
          { name = "CORS_ORIGINS", value = "https://${aws_cloudfront_distribution.main.domain_name}" }
        ],
        var.enable_cerebras ? [
          { name = "CEREBRAS_MODEL", value = var.cerebras_model }
        ] : []
      )
      secrets = concat(
        [
          {
            name      = "DATABASE_URL"
            valueFrom = aws_secretsmanager_secret.database_url.arn
          },
          {
            name      = "AGENTSHIELD_RECEIPT_SIGNING_SECRET"
            valueFrom = aws_secretsmanager_secret.receipt_signing_secret.arn
          },
          {
            name      = "GROQ_API_KEY"
            valueFrom = aws_secretsmanager_secret.groq_api_key.arn
          },
          {
            name      = "AGENTSHIELD_RELEASE_APPROVERS"
            valueFrom = "${aws_secretsmanager_secret.release_approver_binding.arn}:emails::"
          },
          {
            name      = "AGENTSHIELD_RELEASE_APPROVER_IDENTITIES"
            valueFrom = "${aws_secretsmanager_secret.release_approver_binding.arn}:identities::"
          }
        ],
        var.enable_cerebras ? [
          {
            name      = "CEREBRAS_API_KEY"
            valueFrom = aws_secretsmanager_secret.cerebras_api_key[0].arn
          }
        ] : []
      )
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.backend.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "backend"
        }
      }
      healthCheck = {
        command     = ["CMD-SHELL", "curl -fsS http://127.0.0.1:8000/api/ready || exit 1"]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 25
      }
    }
  ])

  tags = {
    Name = "${local.name_prefix}-backend-td"
  }
}

resource "aws_ecs_service" "backend" {
  name                              = "${local.name_prefix}-backend-svc"
  cluster                           = aws_ecs_cluster.main.id
  task_definition                   = aws_ecs_task_definition.backend.arn
  desired_count                     = var.ecs_desired_count
  launch_type                       = "FARGATE"
  enable_execute_command            = var.enable_ssm_exec
  health_check_grace_period_seconds = 60

  # Single-worker deployment invariant: stop old task before starting replacement (0/100 prevents overlapping workers).
  deployment_minimum_healthy_percent = 0
  deployment_maximum_percent         = 100

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  # Public subnet + restricted SG gives NAT-free outbound HTTPS without exposing any inbound public ports.
  network_configuration {
    subnets          = [for s in aws_subnet.public : s.id]
    security_groups  = [aws_security_group.ecs_task.id]
    assign_public_ip = true
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.backend.arn
    container_name   = "agentshield-backend"
    container_port   = 8000
  }

  lifecycle {
    precondition {
      condition     = var.ecs_desired_count == 0 || can(regex("^sha256:[0-9a-f]{64}$", var.backend_image_tag_or_digest))
      error_message = "Stage 2 activation (ecs_desired_count = 1) requires an immutable ECR digest (sha256:<64-hex>) in backend_image_tag_or_digest."
    }
    precondition {
      condition     = var.ecs_desired_count == 0 || length(try(one(data.aws_ecr_image.backend[*].image_digest), "")) > 0
      error_message = "Target ECR image digest was not found in Amazon ECR. Push the container image and pass its @sha256 digest before setting ecs_desired_count = 1."
    }
  }

  depends_on = [
    aws_lb_listener.backend_http,
    aws_vpc_security_group_ingress_rule.alb_from_cloudfront_vpc_origin,
    aws_iam_role_policy.ecs_task_execution,
    aws_iam_role_policy.ecs_task_ssm,
    aws_secretsmanager_secret_version.database_url,
    aws_secretsmanager_secret_version.receipt_signing_secret,
    aws_secretsmanager_secret_version.release_approver_binding,
  ]

  tags = {
    Name = "${local.name_prefix}-backend-svc"
  }
}
