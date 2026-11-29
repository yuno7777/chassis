resource "aws_vpc" "chassis" {
  cidr_block           = var.vpc_cidr
  enable_dns_hostnames = true
  enable_dns_support   = true

  tags = {
    Name        = "chassis-${var.environment}-vpc"
    Environment = var.environment
    ManagedBy   = "terraform"
  }
}

resource "aws_subnet" "tenant" {
  for_each = var.tenants

  vpc_id                  = aws_vpc.chassis.id
  cidr_block              = each.value.cidr_subnet
  map_public_ip_on_launch = false

  tags = {
    Name        = "chassis-${var.environment}-${each.key}-private"
    TenantId    = each.value.tenant_id
    Environment = var.environment
  }
}

resource "aws_security_group" "tenant_isolation" {
  for_each = var.tenants

  name        = "chassis-${var.environment}-${each.key}-sg"
  description = "Strict tenant boundary for ${each.key}; blocks cross-tenant lateral traffic"
  vpc_id      = aws_vpc.chassis.id

  # Allow egress ONLY to shared Postgres checkpoint database
  egress {
    description = "Postgres checkpoint database"
    from_port   = 5432
    to_port     = 5432
    protocol    = "tcp"
    cidr_blocks = [var.postgres_cidr]
  }

  # Allow egress ONLY to this tenant's declared enterprise API / sandbox CIDR
  egress {
    description = "Tenant-scoped enterprise API boundary"
    from_port   = 443
    to_port     = 8443
    protocol    = "tcp"
    cidr_blocks = [each.value.sandbox_cidr]
  }

  tags = {
    Name        = "chassis-${var.environment}-${each.key}-sg"
    TenantId    = each.value.tenant_id
    Environment = var.environment
  }
}

resource "aws_kms_key" "tenant" {
  for_each = var.tenants

  description             = "Dedicated KMS key for Chassis tenant ${each.key}"
  deletion_window_in_days = 14
  enable_key_rotation     = true

  tags = {
    Name        = "chassis-${var.environment}-${each.key}-kms"
    TenantId    = each.value.tenant_id
    Environment = var.environment
  }
}

resource "aws_kms_alias" "tenant" {
  for_each = var.tenants

  name          = "alias/chassis-${var.environment}-${each.key}"
  target_key_id = aws_kms_key.tenant[each.key].key_id
}

resource "aws_secretsmanager_secret" "tenant_credentials" {
  for_each = var.tenants

  name        = "chassis/${var.environment}/${each.key}/credentials"
  description = "Encrypted credentials namespace for Chassis tenant ${each.key}"
  kms_key_id  = aws_kms_key.tenant[each.key].arn

  tags = {
    Name        = "chassis-${var.environment}-${each.key}-secrets"
    TenantId    = each.value.tenant_id
    Environment = var.environment
  }
}
