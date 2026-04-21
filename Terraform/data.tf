#--------------------------------------------------------------
# Data source: Bedrock agent IAM role (created in Bedrock folder)
#--------------------------------------------------------------

data "aws_iam_role" "bedrock_agent_role" {
  name = var.bedrock_agent_role_name
}

#--------------------------------------------------------------
# Data source: Bedrock agent pass-role policy (created in Bedrock folder)
#--------------------------------------------------------------

data "aws_iam_policy" "bedrock_pass_role_policy" {
  name = "bedrock_agent_pass_role_policy"
}

#--------------------------------------------------------------
# Data source: Redshift Serverless workgroup (staging)
#--------------------------------------------------------------

data "aws_redshiftserverless_workgroup" "redshift_staging" {
  count = var.redshift_staging_workgroup_name != "" ? 1 : 0

  workgroup_name = var.redshift_staging_workgroup_name
}

#--------------------------------------------------------------
# Data source: Secrets Manager secret for Redshift staging auth
#--------------------------------------------------------------

data "aws_secretsmanager_secret" "redshift_staging" {
  count = var.redshift_staging_secret_name != "" ? 1 : 0

  name = var.redshift_staging_secret_name
}

#--------------------------------------------------------------
# Data source: Bedrock inference profile ARNs (ACTIVE, SYSTEM_DEFINED)
# Runs AWS CLI list-inference-profiles; uses default AWS credentials.
#--------------------------------------------------------------

data "external" "bedrock_foundation_model_arns" {
  program = ["python3", "${path.module}/scripts/list_foundation_model_arns.py"]
  query = {
    region = var.region
  }
}
