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
  description = "Name of the ingestion Lambda. Also names its log group."
  type        = string
  default     = "odie-fetch-odds"
}

variable "odds_api_base_url" {
  description = "Base URL of The Odds API."
  type        = string
  default     = "https://api.the-odds-api.com/v4"
}

variable "odds_sport_keys" {
  description = "Odds API sport keys to ingest. Each one costs credits on every live run."
  type        = list(string)
  default = [
    "soccer_epl",
    "soccer_spain_la_liga",
    "soccer_italy_serie_a",
    "soccer_germany_bundesliga",
    "soccer_france_ligue_one",
  ]
}

variable "odds_regions" {
  description = "Comma-separated bookmaker regions."
  type        = string
  default     = "eu"
}

variable "odds_markets" {
  description = "Comma-separated Odds API markets. The endpoint used does not offer btts."
  type        = string
  default     = "h2h,totals"
}

variable "odds_use_synthetic_fallback" {
  description = "Generate synthetic ticks when live odds are unavailable. Turn off for real AWS."
  type        = bool
  default     = true
}

variable "odds_synthetic_match_count" {
  description = "Number of synthetic matches per day."
  type        = number
  default     = 3
}

variable "odds_ttl_days" {
  description = "Days until DynamoDB deletes a tick."
  type        = number
  default     = 30
}

variable "tags" {
  description = "Tags applied to every taggable resource."
  type        = map(string)
  default = {
    Project   = "odie"
    ManagedBy = "terraform"
  }
}
