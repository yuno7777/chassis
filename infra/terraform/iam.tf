data "aws_iam_policy_document" "worker_assume_role" {
  statement {
    effect  = "Allow"
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "tenant_worker" {
  for_each = var.tenants

  name               = "chassis-${var.environment}-${each.key}-worker"
  assume_role_policy = data.aws_iam_policy_document.worker_assume_role.json

  tags = {
    Name        = "chassis-${var.environment}-${each.key}-worker"
    TenantId    = each.value.tenant_id
    Environment = var.environment
  }
}

data "aws_iam_policy_document" "tenant_least_privilege" {
  for_each = var.tenants

  statement {
    sid    = "AllowOwnTenantSecrets"
    effect = "Allow"
    actions = [
      "secretsmanager:GetSecretValue",
      "secretsmanager:DescribeSecret"
    ]
    resources = [
      "arn:aws:secretsmanager:${var.aws_region}:*:secret:chassis/${var.environment}/${each.key}/*"
    ]
  }

  statement {
    sid    = "AllowOwnTenantKmsDecrypt"
    effect = "Allow"
    actions = [
      "kms:Decrypt",
      "kms:DescribeKey"
    ]
    resources = [
      aws_kms_key.tenant[each.key].arn
    ]
  }

  statement {
    sid    = "ExplicitDenyOtherTenantSecrets"
    effect = "Deny"
    actions = [
      "secretsmanager:*"
    ]
    not_resources = [
      "arn:aws:secretsmanager:${var.aws_region}:*:secret:chassis/${var.environment}/${each.key}/*"
    ]
  }
}

resource "aws_iam_role_policy" "tenant_least_privilege" {
  for_each = var.tenants

  name   = "chassis-${var.environment}-${each.key}-least-privilege"
  role   = aws_iam_role.tenant_worker[each.key].id
  policy = data.aws_iam_policy_document.tenant_least_privilege[each.key].json
}
