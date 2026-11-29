output "vpc_id" {
  description = "Shared Chassis VPC ID"
  value       = aws_vpc.chassis.id
}

output "tenant_iam_role_arns" {
  description = "Map of tenant ID to least-privilege worker IAM role ARN"
  value       = { for k, v in aws_iam_role.tenant_worker : k => v.arn }
}

output "tenant_secret_arns" {
  description = "Map of tenant ID to isolated Secrets Manager secret ARN"
  value       = { for k, v in aws_secretsmanager_secret.tenant_credentials : k => v.arn }
}

output "tenant_kms_key_arns" {
  description = "Map of tenant ID to dedicated KMS key ARN"
  value       = { for k, v in aws_kms_key.tenant : k => v.arn }
}

output "tenant_security_group_ids" {
  description = "Map of tenant ID to isolated security group ID"
  value       = { for k, v in aws_security_group.tenant_isolation : k => v.id }
}
