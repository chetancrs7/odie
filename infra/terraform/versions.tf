terraform {
  required_version = ">= 1.9.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
    # Builds the Lambda zip.
    archive = {
      source  = "hashicorp/archive"
      version = "~> 2.4"
    }
  }

  # NOTE: local state is used for LocalStack development.
  # Production would use:
  # backend "s3" {
  #   bucket         = "odie-tfstate"
  #   key            = "terraform.tfstate"
  #   region         = "us-east-1"
  #   dynamodb_table = "odie-tfstate-lock"
  #   encrypt        = true
  # }
}
