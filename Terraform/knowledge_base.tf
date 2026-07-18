#--------------------------------------------------------------
# Bedrock Knowledge Base (Redshift staging – structured data)
# Used by the data-tests-generator agent for schema-aware SQL test generation.
#--------------------------------------------------------------

resource "aws_bedrockagent_knowledge_base" "redshift_staging" {
  count = var.redshift_staging_workgroup_name != "" && var.redshift_staging_secret_name != "" && var.redshift_staging_database_name != "" ? 1 : 0

  name        = var.redshift_staging_knowledge_base_name
  description = "Redshift staging cluster schema for SQL test query generation"
  role_arn    = aws_iam_role.bedrock_knowledge_base_role.arn

  knowledge_base_configuration {
    type = "SQL"

    sql_knowledge_base_configuration {
      type = "REDSHIFT"

      redshift_configuration {
        query_engine_configuration {
          type = "SERVERLESS"

          serverless_configuration {
            workgroup_arn = data.aws_redshiftserverless_workgroup.redshift_staging[0].arn

            auth_configuration {
              type                         = "USERNAME_PASSWORD"
              username_password_secret_arn = data.aws_secretsmanager_secret.redshift_staging[0].arn
            }
          }
        }
        query_generation_configuration {
          execution_timeout_seconds = 200
        }

        storage_configuration {
          type = "REDSHIFT"

          redshift_configuration {
            database_name = var.redshift_staging_database_name
          }
        }
      }
    }
  }

  tags = merge(
    var.tags,
    {
      Name = var.redshift_staging_knowledge_base_name
    }
  )
}

#--------------------------------------------------------------
# Bedrock Data Source for Redshift Knowledge Base
#--------------------------------------------------------------

resource "aws_bedrockagent_data_source" "redshift_staging" {
  count = length(aws_bedrockagent_knowledge_base.redshift_staging) > 0 ? 1 : 0

  knowledge_base_id = aws_bedrockagent_knowledge_base.redshift_staging[0].id
  name              = "${var.redshift_staging_knowledge_base_name}-data-source"
  description       = "Redshift staging database schema for SQL test generation"

  data_source_configuration {
    type = "REDSHIFT_METADATA"
  }

  lifecycle {
    replace_triggered_by = [aws_bedrockagent_knowledge_base.redshift_staging]
  }
}

#--------------------------------------------------------------
# Associate each data-tests-generator agent with Redshift knowledge base
#--------------------------------------------------------------

resource "aws_bedrockagent_agent_knowledge_base_association" "data_tests_generator" {
  for_each = length(aws_bedrockagent_knowledge_base.redshift_staging) > 0 ? aws_bedrockagent_agent.agents : {}

  depends_on = [
    time_sleep.wait_for_agent_preparation,
    aws_bedrockagent_data_source.redshift_staging
  ]

  agent_id             = each.value.agent_id
  agent_version        = "DRAFT"
  knowledge_base_id    = aws_bedrockagent_knowledge_base.redshift_staging[0].id
  description          = "Redshift staging schema for generating realistic SQL test queries"
  knowledge_base_state = "ENABLED"
}

#--------------------------------------------------------------
# Start ingestion job to sync Redshift metadata (query engine status)
# There is no native Terraform resource for ingestion jobs; we trigger
# StartIngestionJob via AWS CLI so the data source moves to "synced".
#--------------------------------------------------------------

resource "terraform_data" "redshift_staging_sync" {
  count = length(aws_bedrockagent_data_source.redshift_staging) > 0 ? 1 : 0

  triggers_replace = [
    aws_bedrockagent_data_source.redshift_staging[0].id,
    aws_bedrockagent_knowledge_base.redshift_staging[0].id,
  ]

  provisioner "local-exec" {
    command = <<-EOT
      eval "$(aws sts assume-role --role-arn "arn:aws:iam::${var.account_id}:role/TerraformBIRole" --role-session-name Terraform --output json | python3 -c '
import sys, json
def sh_escape(s):
    return s.replace("\\\\", "\\\\\\\\").replace("\"", "\\\\\"")
c = json.load(sys.stdin)["Credentials"]
for name, key in [("AWS_ACCESS_KEY_ID", "AccessKeyId"), ("AWS_SECRET_ACCESS_KEY", "SecretAccessKey"), ("AWS_SESSION_TOKEN", "SessionToken")]:
    print("export", name + "=\"" + sh_escape(c[key]) + "\"")
')" && \
      aws bedrock-agent start-ingestion-job --knowledge-base-id ${aws_bedrockagent_knowledge_base.redshift_staging[0].id} --data-source-id ${aws_bedrockagent_data_source.redshift_staging[0].data_source_id} --region ${var.region}
    EOT
  }

  depends_on = [time_sleep.wait_for_agent_preparation]
}
