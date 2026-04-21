terraform {  
  backend "s3" {
    bucket               = "..."
    workspace_key_prefix = "..."
    key                  = "..."
    region               = "..."
    dynamodb_table       = "..."
  }
}

provider "aws" {
  region = var.region
  assume_role {
    role_arn     = "..."
    session_name = "Terraform"
  }
}

provider "external" {}
