terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.60"
    }
  }

  # Configure a remote backend before the first apply; local state does not
  # survive a laptop and cannot be locked.
  # backend "s3" {
  #   bucket         = "example-terraform-state"
  #   key            = "voice-protocol/terraform.tfstate"
  #   region         = "eu-central-1"
  #   dynamodb_table = "example-terraform-locks"
  #   encrypt        = true
  # }
}

provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Application = "voice-protocol"
      Environment = var.environment
      ManagedBy   = "terraform"
    }
  }
}
