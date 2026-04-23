account_id   = ""
account_name = ""
region       = ""
terraform_runtime_account_id = ""

bedrock_agent_role_name = "bedrock_agent_role"

agents = {
  data-tests-generator = {
    description                 = "Test data assistant that generates realistic SQL test queries using schema from the knowledge base"
    idle_session_ttl_in_seconds = 1800
    aliases = {
      "version-1" = {
        description = "Development version 1"
      }
    }
  }
}

# Redshift staging knowledge base (used by data-tests-generator agent)
redshift_staging_workgroup_name      = "..."
redshift_staging_secret_name         = "..."
redshift_staging_database_name       = "..."
redshift_staging_knowledge_base_name = "data-tests-generator-redshift-staging"

tags = {
  team        = "DE"
  Project     = "Data Tests Generator"
  Environment = "dev"
  Department  = "data"
  Application = "Bedrock-QG"
  Workload    = "Data Tests Generator"
  Owner       = "DE"
  Maintainer  = "DE"
  AlwaysOn    = "true"
}
