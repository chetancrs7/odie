variable "aws_region" {
  description = "AWS region for every resource."
  type        = string
  default     = "us-east-1"
}

variable "localstack_endpoint" {
  description = "Base URL of LocalStack; every service endpoint points here."
  type        = string
  default     = "http://localhost:4566"
}

variable "project_name" {
  description = "Prefix for resource names."
  type        = string
  default     = "odie"
}

variable "environment" {
  description = "Deployment environment, used in names such as the SSM parameter path."
  type        = string
  default     = "local"

  validation {
    condition     = contains(["local", "staging", "production"], var.environment)
    error_message = "environment must be one of: local, staging, production."
  }
}

variable "models_bucket_name" {
  description = "S3 bucket for trained model artifacts."
  type        = string
  default     = "odie-models"
}

variable "odds_table_name" {
  description = "DynamoDB table for raw odds ticks."
  type        = string
  default     = "odie-odds-ticks"
}

variable "event_rule_schedule" {
  description = "EventBridge schedule expression for odds ingestion."
  type        = string
  default     = "rate(15 minutes)"
}

variable "odds_api_key" {
  description = "Initial value of the odds API key in SSM. Later changes to the parameter are not overwritten."
  type        = string
  sensitive   = true
  default     = "PLACEHOLDER_SET_ME"
}

variable "log_retention_days" {
  description = "Retention for the ingestion Lambda's log group, in days."
  type        = number
  default     = 14
}

variable "lambda_function_name" {
  description = "Name of the ingestion Lambda. Names its log group now; the function itself is added in feat/ingestion."
  type        = string
  default     = "odie-fetch-odds"
}

variable "tags" {
  description = "Tags applied to every taggable resource."
  type        = map(string)
  default = {
    Project   = "odie"
    ManagedBy = "terraform"
  }
}
