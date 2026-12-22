# Odie's AWS resources, created against LocalStack rather than a real account.
#
# Start LocalStack first (`make dev-up`), then from the repo root:
#   make tf-init && make tf-plan && make tf-apply   # create
#   make tf-verify                                  # check with boto3
#   make tf-destroy                                 # remove
#
# The credentials below are LocalStack's dummy values; nothing here reaches AWS.

provider "aws" {
  region     = var.aws_region
  access_key = "test"
  secret_key = "test"

  skip_credentials_validation = true
  skip_metadata_api_check     = true
  skip_requesting_account_id  = true
  s3_use_path_style           = true

  endpoints {
    s3       = var.localstack_endpoint
    dynamodb = var.localstack_endpoint
    iam      = var.localstack_endpoint
    ssm      = var.localstack_endpoint
    events   = var.localstack_endpoint
    lambda   = var.localstack_endpoint # used from feat/ingestion onwards
    logs     = var.localstack_endpoint
    sts      = var.localstack_endpoint
  }
}

locals {
  tags = merge(var.tags, { Environment = var.environment })
}
