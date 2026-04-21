#--------------------------------------------------------------
# AWS Bedrock Infrastructure (Data Tests Generator / QG)
#--------------------------------------------------------------

#--------------------------------------------------------------
# Expand agents: one agent per foundation model from external data.
# Agent name = "{template_key}-{short_model_id}" with postfix omitted
# (e.g. -20241022-v1:0). Dots and colons replaced by hyphens (AWS allows only a-z, A-Z, 0-9, _, -).
# When multiple model versions share the same safe name, we create one agent (first model wins).
#--------------------------------------------------------------

locals {
  bedrock_model_arns = jsondecode(data.external.bedrock_foundation_model_arns.result.model_arns_json)

  _agent_candidates = flatten([
    for tpl_key, tpl_val in var.agents : [
      for model_arn in local.bedrock_model_arns : {
        model_id  = split("/", model_arn)[1]
        model_arn = model_arn
        safe_name = "${tpl_key}-${replace(replace(flatten([try(regex("^(.*)-[0-9]{8}-v[0-9].*$", split("/", model_arn)[1]), split("/", model_arn)[1])])[0], ".", "-"), ":", "-")}"
        tpl_key   = tpl_key
        tpl_val   = tpl_val
      }
    ]
  ])

  _first_per_safe_name = {
    for i, p in local._agent_candidates : p.safe_name => p
    if index([for x in local._agent_candidates : x.safe_name], p.safe_name) == i
  }

  expanded_agents = {
    for k, v in local._first_per_safe_name : k => {
      foundation_model            = v.model_arn
      description                 = v.tpl_val.description
      idle_session_ttl_in_seconds = v.tpl_val.idle_session_ttl_in_seconds
      aliases                     = v.tpl_val.aliases
      instruction_key             = v.tpl_key
    }
  }

  agent_instructions = {
    for agent_key, agent_val in local.expanded_agents : agent_key => file("${path.module}/instructions/${agent_val.instruction_key}.txt")
  }
}
