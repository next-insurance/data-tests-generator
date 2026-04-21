terraform {
  required_version = "=1.7.5"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "=6.31.0"
    }
    time = {
      source  = "hashicorp/time"
      version = "~> 0.9"
    }
    external = {
      source  = "hashicorp/external"
      version = "~> 2.0"
    }
  }
}
