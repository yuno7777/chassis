variable "aws_region" {
  description = "AWS region for Chassis deployment"
  type        = string
  default     = "us-east-1"
}

variable "environment" {
  description = "Deployment environment name"
  type        = string
  default     = "prod"
}

variable "vpc_cidr" {
  description = "CIDR block for the shared Chassis VPC"
  type        = string
  default     = "10.42.0.0/16"
}

variable "postgres_cidr" {
  description = "CIDR block of the shared Postgres checkpoint database subnet"
  type        = string
  default     = "10.42.250.0/24"
}

variable "tenants" {
  description = "Declarative map of isolated enterprise tenants"
  type = map(object({
    tenant_id      = string
    cidr_subnet    = string
    sandbox_cidr   = string
    rate_limit_rpm = number
    secret_keys    = list(string)
  }))
  default = {
    freight_logistics = {
      tenant_id      = "freight_logistics"
      cidr_subnet    = "10.42.10.0/24"
      sandbox_cidr   = "10.42.110.0/24"
      rate_limit_rpm = 60
      secret_keys    = ["erp_api_key", "customs_portal_token"]
    }
    saas_it_onboarding = {
      tenant_id      = "saas_it_onboarding"
      cidr_subnet    = "10.42.20.0/24"
      sandbox_cidr   = "10.42.120.0/24"
      rate_limit_rpm = 90
      secret_keys    = ["okta_api_token", "jira_webhook_secret", "slack_bot_token"]
    }
  }
}
