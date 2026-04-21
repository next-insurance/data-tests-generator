#--------------------------------------------------------------
# AWS Bedrock Agents (Data Tests Generator)
#--------------------------------------------------------------

resource "aws_bedrockagent_agent" "agents" {
  for_each = local.expanded_agents

  agent_name                  = each.key
  agent_resource_role_arn     = data.aws_iam_role.bedrock_agent_role.arn
  foundation_model            = replace(each.value.foundation_model, var.terraform_runtime_account_id, var.account_id)
  instruction                 = local.agent_instructions[each.key]
  description                 = each.value.description != "" ? each.value.description : null
  idle_session_ttl_in_seconds = each.value.idle_session_ttl_in_seconds
  prepare_agent               = true

  tags = merge(
    var.tags,
    {
      Name = each.key
    }
  )
}

#--------------------------------------------------------------
# Wait for Agent Preparation to Complete
#--------------------------------------------------------------

resource "time_sleep" "wait_for_agent_preparation" {
  for_each = aws_bedrockagent_agent.agents

  depends_on = [aws_bedrockagent_agent.agents, aws_bedrockagent_agent_alias.agent_aliases]

  create_duration = "60s"
}

#--------------------------------------------------------------
# AWS Bedrock Agent Aliases
#--------------------------------------------------------------

resource "aws_bedrockagent_agent_alias" "agent_aliases" {
  for_each = {
    for pair in flatten([
      for agent_key, agent_value in local.expanded_agents : [
        for alias_key, alias_value in agent_value.aliases : {
          agent_key  = agent_key
          alias_key  = alias_key
          alias_conf = alias_value
        }
      ]
    ]) : "${pair.agent_key}.${pair.alias_key}" => pair
  }

  agent_id         = aws_bedrockagent_agent.agents[each.value.agent_key].agent_id
  agent_alias_name = each.value.alias_key
  description      = each.value.alias_conf.description != "" ? each.value.alias_conf.description : null

  dynamic "routing_configuration" {
    for_each = each.value.alias_conf.agent_version != null && each.value.alias_conf.agent_version != "" ? [1] : []
    content {
      agent_version = each.value.alias_conf.agent_version
    }
  }

  tags = merge(
    var.tags,
    {
      Name = "${each.value.agent_key}-${each.value.alias_key}"
    }
  )
}


#--------------------------------------------------------------
resource "aws_bedrockagent_agent" "overseer_agent" {
  agent_name                  = "overseer_agent"
  agent_resource_role_arn     = data.aws_iam_role.bedrock_agent_role.arn
  foundation_model            = "arn:aws:bedrock:${var.region}:${var.account_id}:inference-profile/us.anthropic.claude-sonnet-4-20250514-v1:0"
  instruction                 = "You are a helpful assistant. You are helpful and friendly."
  description                 = "Overseet agents to help with multiple tasks, such as tests deduping and more"
  idle_session_ttl_in_seconds = 180
  prepare_agent               = true
}