variable "region" {
  description = "AWS region"
  type        = string
  default     = "us-west-2"
}

variable "account_id" {
  description = "AWS account ID"
  type        = string
}

variable "terraform_runtime_account_id" {
  description = "AWS account ID of the account running Terraform"
  type        = string
}

variable "account_name" {
  description = "AWS account name (used for AWS CLI profile references)"
  type        = string
  default     = ""

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9-.]{0,256}[a-z0-9]$", var.account_name))
    error_message = "The account name must contain only lowercase letters, numbers, dots, and hyphens, and must start and end with a letter or number maximum 255 characters long"
  }
}

variable "bedrock_agent_role_name" {
  description = "Name of the Bedrock agent IAM role (must exist; created in the Bedrock folder)"
  type        = string
  default     = "bedrock_agent_default_role"

  validation {
    condition     = can(regex("^[a-z0-9][a-z0-9_.-]{0,256}[a-z0-9]$", var.bedrock_agent_role_name))
    error_message = "The agent role name must contain only lowercase letters, numbers, dots, hyphens, and underscores, and must start and end with a letter or number maximum 255 characters long"
  }
}

variable "tags" {
  description = "Tags to apply to resources"
  type        = map(string)
  default     = {}
}

variable "agents" {
  description = "Map of agent templates (key = logical name, e.g. data-tests-generator). One Bedrock agent is created per foundation model from data.external.bedrock_foundation_model_arns. Instructions MUST be provided at instructions/{template_key}.txt."
  type = map(object({
    description                 = optional(string, "")
    idle_session_ttl_in_seconds = optional(number, 1800)
    aliases = map(object({
      description   = optional(string, "")
      agent_version = optional(string, null) # If null/omitted, AWS creates a new version automatically. Use "DRAFT" or numbered versions like "1", "2" to reference existing versions.
    }))
  }))
  default = {}
}

#--------------------------------------------------------------
# Redshift staging knowledge base (for data-tests-generator agent)
#--------------------------------------------------------------

variable "redshift_staging_workgroup_name" {
  description = "Name of the Redshift Serverless workgroup for the staging cluster (looked up via data source to get ARN). Required to create the Redshift-backed knowledge base."
  type        = string
  default     = ""
}

variable "redshift_staging_secret_name" {
  description = "Secrets Manager secret name for Redshift staging DB auth (e.g. bi/stg/redshift). Required to create the Redshift-backed knowledge base."
  type        = string
  default     = ""
}

variable "redshift_staging_database_name" {
  description = "Redshift database name for the staging cluster. Required to create the Redshift-backed knowledge base."
  type        = string
  default     = ""
}

variable "redshift_staging_knowledge_base_name" {
  description = "Name of the Bedrock knowledge base connected to Redshift staging."
  type        = string
  default     = "data-tests-generator-redshift-staging"
}

variable "sns_email_recipient" {
  description = "Email address to receive SNS topic notifications."
  type        = string
  default     = "mikys@next-insurance.com"
}
