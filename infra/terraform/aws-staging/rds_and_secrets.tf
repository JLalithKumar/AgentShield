resource "random_password" "rds_master" {
  length  = 32
  special = false
}

resource "random_password" "receipt_signing_secret" {
  length  = 48
  special = false
}

resource "random_id" "rds_snapshot_suffix" {
  byte_length = 4
}

resource "aws_db_subnet_group" "postgres" {
  name       = "${local.name_prefix}-db-subnets"
  subnet_ids = [for s in aws_subnet.private : s.id]

  tags = {
    Name = "${local.name_prefix}-db-subnets"
  }
}

resource "aws_db_parameter_group" "postgres" {
  name   = "${local.name_prefix}-pg16-params"
  family = "postgres16"

  parameter {
    name         = "rds.force_ssl"
    value        = "1"
    apply_method = "pending-reboot"
  }

  tags = {
    Name = "${local.name_prefix}-pg16-params"
  }
}

resource "aws_db_instance" "postgres" {
  identifier                 = "${local.name_prefix}-postgres"
  engine                     = "postgres"
  engine_version             = "16"
  instance_class             = var.rds_instance_class
  allocated_storage          = var.rds_allocated_storage_gb
  max_allocated_storage      = var.rds_max_allocated_storage_gb
  storage_type               = "gp3"
  storage_encrypted          = true
  db_name                    = "agentshield"
  username                   = "agentshield_app"
  password                   = random_password.rds_master.result
  port                       = 5432
  publicly_accessible        = false
  multi_az                   = false
  db_subnet_group_name       = aws_db_subnet_group.postgres.name
  vpc_security_group_ids     = [aws_security_group.rds.id]
  parameter_group_name       = aws_db_parameter_group.postgres.name
  backup_retention_period    = var.rds_backup_retention_days
  deletion_protection        = var.rds_deletion_protection
  skip_final_snapshot        = var.rds_skip_final_snapshot
  final_snapshot_identifier  = var.rds_skip_final_snapshot ? null : "${local.name_prefix}-final-${random_id.rds_snapshot_suffix.hex}"
  auto_minor_version_upgrade = true
  apply_immediately          = true

  tags = {
    Name = "${local.name_prefix}-postgres"
  }
}

resource "aws_secretsmanager_secret" "database_url" {
  name                    = "${local.name_prefix}/database-url"
  description             = "RDS PostgreSQL TLS connection string for AgentShield backend"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "database_url" {
  secret_id     = aws_secretsmanager_secret.database_url.id
  secret_string = "postgresql+psycopg2://${aws_db_instance.postgres.username}:${random_password.rds_master.result}@${aws_db_instance.postgres.address}:${aws_db_instance.postgres.port}/${aws_db_instance.postgres.db_name}?sslmode=verify-full&sslrootcert=/etc/ssl/certs/rds-global-bundle.pem"
}

resource "aws_secretsmanager_secret" "receipt_signing_secret" {
  name                    = "${local.name_prefix}/receipt-signing-secret"
  description             = "Stable HMAC-SHA256 signing secret for banking tool receipts"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "receipt_signing_secret" {
  secret_id     = aws_secretsmanager_secret.receipt_signing_secret.id
  secret_string = random_password.receipt_signing_secret.result
}

# Operator injects actual GROQ_API_KEY out of band via AWS CLI/Console before Stage 2 activation (ecs_desired_count = 1).
# No secret_version is written by Terraform so real credentials never enter git or terraform.tfstate.
resource "aws_secretsmanager_secret" "groq_api_key" {
  name                    = "${local.name_prefix}/groq-api-key"
  description             = "Groq API bearer key injected securely out-of-band"
  recovery_window_in_days = 0
}

# Opt-in Cerebras API key secret; operator injects actual CEREBRAS_API_KEY out-of-band when enable_cerebras = true.
resource "aws_secretsmanager_secret" "cerebras_api_key" {
  count = var.enable_cerebras ? 1 : 0

  name                    = "${local.name_prefix}/cerebras-api-key"
  description             = "Cerebras API bearer key injected securely out-of-band"
  recovery_window_in_days = 0
}

# Operator binds verified approver accounts out-of-band after running scripts/provision_release_approver.py:
#   {"emails":"approver@company.com","identities":"<64-hex-sha256-fingerprint>"}
# Empty initial values fail closed (zero release approvers active until explicitly bound).
resource "aws_secretsmanager_secret" "release_approver_binding" {
  name                    = "${local.name_prefix}/release-approver-binding"
  description             = "Out-of-band release approver emails and SHA-256 credential-bound fingerprints"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "release_approver_binding" {
  secret_id     = aws_secretsmanager_secret.release_approver_binding.id
  secret_string = jsonencode({ emails = "", identities = "" })

  lifecycle {
    ignore_changes = [secret_string]
  }
}
