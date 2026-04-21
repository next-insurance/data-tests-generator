output "bedrock_agent_role_arn" {
  description = "ARN of the Bedrock agent IAM role (from Bedrock folder)"
  value       = data.aws_iam_role.bedrock_agent_role.arn
}

output "bedrock_agent_role_name" {
  description = "Name of the Bedrock agent IAM role"
  value       = data.aws_iam_role.bedrock_agent_role.name
}

output "bedrock_agent_role_id" {
  description = "ID of the Bedrock agent IAM role"
  value       = data.aws_iam_role.bedrock_agent_role.id
}

output "bedrock_pass_role_policy_arn" {
  description = "ARN of the IAM policy that allows passing the Bedrock agent role (from Bedrock folder)"
  value       = data.aws_iam_policy.bedrock_pass_role_policy.arn
}

output "bedrock_agents" {
  description = "Map of all Bedrock agents (key: agent_name, value: agent details)"
  value = {
    for agent_key, agent in aws_bedrockagent_agent.agents : agent_key => {
      agent_id   = agent.agent_id
      agent_arn  = agent.agent_arn
      agent_name = agent.agent_name
    }
  }
}

output "bedrock_agent_aliases" {
  description = "Map of all Bedrock agent aliases (key: agent_name.alias_name, value: alias details)"
  value = {
    for alias_key, alias in aws_bedrockagent_agent_alias.agent_aliases : alias_key => {
      alias_id      = alias.agent_alias_id
      alias_arn     = alias.agent_alias_arn
      alias_name    = alias.agent_alias_name
      agent_id      = alias.agent_id
      agent_version = alias.routing_configuration[0].agent_version
    }
  }
}

output "latest_alias_details" {
  description = "Details of the most recently created/updated alias"
  value = length(aws_bedrockagent_agent_alias.agent_aliases) > 0 ? {
    for alias_key, alias in aws_bedrockagent_agent_alias.agent_aliases : alias_key => {
      alias_id      = alias.agent_alias_id
      alias_name    = alias.agent_alias_name
      agent_version = alias.routing_configuration[0].agent_version
      agent_id      = alias.agent_id
    }
  } : {}
}

output "redshift_staging_knowledge_base" {
  description = "Redshift staging knowledge base (used by data-tests-generator agent), if created"
  value = length(aws_bedrockagent_knowledge_base.redshift_staging) > 0 ? {
    id   = aws_bedrockagent_knowledge_base.redshift_staging[0].id
    arn  = aws_bedrockagent_knowledge_base.redshift_staging[0].arn
    name = aws_bedrockagent_knowledge_base.redshift_staging[0].name
  } : null
}

output "bedrock_knowledge_base_role" {
  description = "IAM role for Bedrock knowledge base (Redshift access)"
  value = {
    arn  = aws_iam_role.bedrock_knowledge_base_role.arn
    name = aws_iam_role.bedrock_knowledge_base_role.name
  }
}

output "bedrock_foundation_model_arns" {
  description = "List of Bedrock foundation model ARNs (ACTIVE, Anthropic or Amazon, TEXT output only)"
  value       = jsondecode(data.external.bedrock_foundation_model_arns.result.model_arns_json)
}
