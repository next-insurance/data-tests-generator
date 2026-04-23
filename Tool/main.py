"""
tests-generator: List Bedrock agents in the current AWS account whose names
start with "data-tests-generator-", and invoke each with the test-generation prompt.
Each agent response is then sent to a Bedrock model for structured JSON output
(test_name, test_description, test_query, expected_result). Agent-produced tests use
expected_result only as the literals "empty" or "not empty" (row-set expectation). After all agents run,
tests are deduplicated via Bedrock (by description) and appended to data-tests.yaml via a GitHub PR.
A random table with OpenMetadata descriptions is chosen each run.

Requires OPEN_METADATA_API_KEY for OpenMetadata API calls. GITHUB_TOKEN is required
to create PRs and to resolve suggested PR owner from commit history.
"""

import argparse
import datetime
import json
import os
import random
import sys
import yaml

# Ensure repo root is on path when run from Tools/tests-generator/
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
import uuid
import boto3
from botocore.exceptions import ClientError
from git_utils import GitUtils
from open_metadata_utils import OpenMetadataUtils

AGENT_NAME_PREFIX = "data-tests-generator-"
REGION = "us-west-2"
PROMPT_FILENAME = "prompts/test-generation-prompt.txt"
TEST_TO_JSON_PROMPT_FILENAME = "prompts/test-to-json-prompt.txt"
DEDUPLICATE_TESTS_PROMPT_FILENAME = "prompts/deduplicate-tests-prompt.txt"
# Model for converting agent output to structured JSON (Bedrock model ID)
TEST_TO_JSON_MODEL_ID = "us.anthropic.claude-sonnet-4-5-20250929-v1:0"
# Higher ceiling for dedupe responses that repeat multiple full tests
DEDUPE_MAX_TOKENS = 8192

PREFIX_FOR_OPEN_METADATA = "redshift_prod_public.prod."
DEFAULT_DATA_TESTS_REPO_PATH = "Airflow/DAGs/dag_data_tests/data-tests.yaml"
DEFAULT_OWNER = "..."
# Bedrock structured output: expected_result must be exactly one of these strings.
EXPECTED_RESULT_VALUES = ("empty", "not empty")


def parse_args():
    parser = argparse.ArgumentParser(description="Generate data tests and open a GitHub PR.")
    parser.add_argument(
        "--yaml-path",
        default=DEFAULT_DATA_TESTS_REPO_PATH,
        help="Repo-relative path to data-tests.yaml (default: %(default)s)",
    )
    return parser.parse_args()


def table_name_key_from_fqn(table_fqn: str) -> str:
    """YAML / prompt table key: drop Redshift prod prefix when present, else full FQN."""
    if table_fqn.startswith(PREFIX_FOR_OPEN_METADATA):
        return table_fqn[len(PREFIX_FOR_OPEN_METADATA) :]
    return table_fqn


def fetch_table_description(table_fqn: str):
    """
    Fetch column metadata for table_fqn from Open Metadata and return a list of
    dicts with "column_name" and "column_description" for use in the prompt.
    """
    columns = OpenMetadataUtils().get_table_columns(table_fqn)
    return [{"column_name": c["name"], "column_description": c["description"] or ""} for c in columns]


def build_prompt_with_metadata(table_fqn: str, table_name_key: str):
    """
    Load the prompt template, fetch table description from Open Metadata,
    substitute <<table_name_here>> and <table_description> content, return final prompt.
    """
    template = load_prompt()
    table_description_list = fetch_table_description(table_fqn)
    table_description_json = json.dumps(table_description_list, indent=2)

    prompt = template.replace("<<table_name_here>>", table_name_key)
    start_tag = "<table_description>"
    end_tag = "</table_description>"
    start = prompt.find(start_tag) + len(start_tag)
    end = prompt.find(end_tag)
    if start > len(start_tag) - 1 and end != -1:
        prompt = prompt[:start] + "\n" + table_description_json + "\n" + prompt[end:]
    return prompt


def load_prompt():
    """Load the test-generation prompt from the prompts text file."""
    path = os.path.join(os.path.dirname(__file__), PROMPT_FILENAME)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def load_test_to_json_prompt():
    """Load the prompt that instructs the model to turn test description into JSON."""
    path = os.path.join(os.path.dirname(__file__), TEST_TO_JSON_PROMPT_FILENAME)
    with open(path, "r", encoding="utf-8") as f:
        return f.read().strip()


def load_deduplicate_tests_prompt():
    """Load the prompt that instructs the model to deduplicate tests by description."""
    path = os.path.join(os.path.dirname(__file__), DEDUPLICATE_TESTS_PROMPT_FILENAME)
    with open(path, "r", encoding="utf-8") as f:
        return f.read().strip()


def get_test_output_schema():
    """Return the JSON schema for structured output: test_name, test_description, test_query, expected_result."""
    return {
        "type": "object",
        "properties": {
            "test_name": {"type": "string"},
            "test_description": {"type": "string"},
            "test_query": {"type": "string"},
            "expected_result": {"type": "string", "enum": list(EXPECTED_RESULT_VALUES)},
        },
        "required": ["test_name", "test_description", "test_query", "expected_result"],
        "additionalProperties": False,
    }


def get_deduplicated_tests_schema():
    """JSON schema for Bedrock output: { tests: [ { ... + generating_agent_name } ] }."""
    item = {
        "type": "object",
        "properties": {
            "test_name": {"type": "string"},
            "test_description": {"type": "string"},
            "test_query": {"type": "string"},
            "expected_result": {"type": "string", "enum": list(EXPECTED_RESULT_VALUES)},
            "generating_agent_name": {"type": "string"},
        },
        "required": [
            "test_name",
            "test_description",
            "test_query",
            "expected_result",
            "generating_agent_name",
        ],
        "additionalProperties": False,
    }
    return {
        "type": "object",
        "properties": {"tests": {"type": "array", "items": item}},
        "required": ["tests"],
        "additionalProperties": False,
    }


def list_bedrock_agents():
    """List all Bedrock agents whose names start with AGENT_NAME_PREFIX."""
    client = boto3.client("bedrock-agent", region_name=REGION)
    paginator = client.get_paginator("list_agents")
    matching = []
    for page in paginator.paginate():
        for summary in page.get("agentSummaries", []):
            name = summary.get("agentName") or ""
            if name.startswith(AGENT_NAME_PREFIX):
                matching.append(summary)
    return matching


def get_agent_alias_id(agent_id: str):
    """Return the first available alias ID for the agent, or None."""
    client = boto3.client("bedrock-agent", region_name=REGION)
    paginator = client.get_paginator("list_agent_aliases")
    for page in paginator.paginate(agentId=agent_id):
        for summary in page.get("agentAliasSummaries", []):
            if summary.get("agentAliasStatus") == "PREPARED":
                return summary.get("agentAliasId")
    return None


def invoke_bedrock_model(
    model_id: str,
    system_prompt: str,
    output_schema: dict,
    user_message: str,
    max_tokens: int = 1024,
) -> str:
    """
    Invoke the Bedrock model with system prompt and JSON schema structured output.
    Reference: airflow_root/dags/pii_llm_classification/helpers._invoke_bedrock_model
    """
    client = boto3.client("bedrock-runtime", region_name=REGION)
    body = {
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": max_tokens,
        "system": system_prompt,
        "messages": [{"role": "user", "content": user_message}],
        "output_config": {
            "format": {"type": "json_schema", "schema": output_schema},
        },
    }
    try:
        response = client.invoke_model(
            modelId=model_id,
            body=json.dumps(body),
        )
        result = json.loads(response["body"].read())
        return result["content"][0]["text"]
    except ClientError as e:
        print(f"Bedrock invoke_model error: {e}", file=sys.stderr)
        raise


def invoke_agent(agent_id: str, agent_alias_id: str, prompt: str) -> str:
    """Invoke the Bedrock agent with the given prompt; return the full response text."""
    client = boto3.client("bedrock-agent-runtime", region_name=REGION)
    session_id = str(uuid.uuid4())
    response = client.invoke_agent(
        agentId=agent_id,
        agentAliasId=agent_alias_id,
        sessionId=session_id,
        inputText=prompt,
    )
    result_parts = []
    for event in response.get("completion", []):
        if "chunk" in event and "bytes" in event["chunk"]:
            result_parts.append(event["chunk"]["bytes"].decode("utf-8"))
    return "".join(result_parts)


def _structured_row_for_dedupe(structured: dict, generating_agent_name: str) -> dict:
    return {
        "test_name": structured["test_name"],
        "test_description": structured["test_description"],
        "test_query": structured["test_query"],
        "expected_result": structured["expected_result"],
        "generating_agent_name": generating_agent_name,
    }


def load_existing_tests_from_data_tests_yaml(table_name_key: str, yaml_repo_path: str, git_utils) -> list[dict]:
    """
    Return tests already in data-tests.yaml for table_name_key, shaped like dedupe rows
    (test_name, test_description, test_query, expected_result, generating_agent_name).
    Fetches the file from GitHub master. Missing key yields [].
    Skips non-dict rows or rows missing required text fields.
    """
    try:
        content, _ = git_utils.get_file_content_from_github(yaml_repo_path, branch="master")
        data = yaml.safe_load(content) or {}
    except Exception:
        return []
    rows = data.get(table_name_key)
    if not isinstance(rows, list):
        return []
    out: list[dict] = []
    for raw in rows:
        if not isinstance(raw, dict):
            continue
        required = ("test_name", "test_description", "test_query", "expected_result")
        if not all(isinstance(raw.get(k), str) and raw.get(k).strip() for k in required):
            continue
        out.append(
            {
                "test_name": raw["test_name"],
                "test_description": raw["test_description"],
                "test_query": raw["test_query"],
                "expected_result": raw["expected_result"],
                "generating_agent_name": str(raw.get("generating_agent_name") or ""),
            }
        )
    return out


def deduplicate_tests_via_bedrock(
    collected: list[tuple[dict, str]],
    existing_yaml_tests: list[dict],
    system_prompt: str,
    model_id: str,
    output_schema: dict,
) -> list[dict]:
    """
    Deduplicate structured tests using Bedrock; primary signal is test_description.
    existing_yaml_tests: rows from data-tests.yaml (same shape) so new tests are not
    duplicated against file contents. collected: list of (structured dict, generating_agent_name).
    """
    if not collected:
        return []
    if len(collected) == 1 and not existing_yaml_tests:
        structured, agent_name = collected[0]
        return [_structured_row_for_dedupe(structured, agent_name)]

    new_rows = [_structured_row_for_dedupe(s, n) for s, n in collected]
    user_message = json.dumps(
        {"existing_in_data_tests_yaml": existing_yaml_tests, "new_from_agents": new_rows},
        indent=2,
    )
    result_json_str = invoke_bedrock_model(
        model_id=model_id,
        system_prompt=system_prompt,
        output_schema=output_schema,
        user_message=user_message,
        max_tokens=DEDUPE_MAX_TOKENS,
    )
    parsed = json.loads(result_json_str)
    tests = parsed.get("tests")
    if not isinstance(tests, list):
        print("Deduplication failed: 'tests' missing or not a list.", file=sys.stderr)
        sys.exit(1)
    if len(collected) > 1 and not existing_yaml_tests and len(tests) == 0:
        print(
            "Deduplication failed: empty 'tests' but multiple new agent tests and no YAML baseline.",
            file=sys.stderr,
        )
        sys.exit(1)
    required = (
        "test_name",
        "test_description",
        "test_query",
        "expected_result",
        "generating_agent_name",
    )
    for i, t in enumerate(tests):
        if not isinstance(t, dict) or any(k not in t for k in required):
            print(f"Deduplication failed: invalid test at index {i}.", file=sys.stderr)
            sys.exit(1)
    return tests


def build_updated_yaml_content(tests: list[dict], owner: str, table_name_key: str, current_yaml_str: str) -> str:
    """
    Append structured test entries to the parsed YAML content and return the serialized result.
    Each dict must include test_name, test_description, test_query, expected_result,
    generating_agent_name. Pure transformation — no I/O.
    """
    data = yaml.safe_load(current_yaml_str) or {}
    if table_name_key not in data or not isinstance(data[table_name_key], list):
        data[table_name_key] = []
    generated_at = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for t in tests:
        entry = {
            "test_name": t["test_name"],
            "test_description": t["test_description"],
            "test_query": t["test_query"],
            "expected_result": t["expected_result"],
            "generated_at": generated_at,
            "generating_agent_name": t["generating_agent_name"],
            "owner": owner,
            "moved_to_pipeline": False,
        }
        data[table_name_key].append(entry)
    return yaml.dump(data, indent=2, default_flow_style=False, sort_keys=False)


def create_pr_with_updated_tests(
    tests: list[dict],
    owner: str,
    table_name_key: str,
    yaml_repo_path: str,
    git_utils,
) -> None:
    """
    Fetch the current YAML from GitHub, append new tests, push to a new branch, and open a PR.
    """
    if not tests:
        print("No tests to add; skipping PR creation.")
        return
    try:
        current_yaml_str, _ = git_utils.get_file_content_from_github(yaml_repo_path, branch="master")
        new_yaml_str = build_updated_yaml_content(tests, owner, table_name_key, current_yaml_str)
        branch_name = (
            f"data-tests-generator/{table_name_key}-"
            f"{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}"
        )
        latest_sha = git_utils.get_latest_commit_sha_for_branch("master")
        git_utils.create_new_branch(branch_name, latest_sha)
        git_utils.update_file_in_branch(
            branch_name,
            new_yaml_str,
            yaml_repo_path,
            commit_message=f"[data-tests-generator] Add tests for {table_name_key}",
        )
        pr = git_utils.create_pull_request(
            title=f"[data-tests-generator] New tests for {table_name_key}",
            head=branch_name,
            base="master",
            body=(
                f"Auto-generated tests for `{table_name_key}`.\n\n"
                f"Owner: {owner}\n"
                f"Tests added: {len(tests)}"
            ),
        )
        print(f"PR created: {pr['html_url']}")
    except Exception as e:
        print(f"  Failed to create PR with updated tests: {e}", file=sys.stderr)
        raise


def main():
    args = parse_args()

    try:
        agents = list_bedrock_agents()
    except Exception as e:
        print(f"Error listing agents: {e}", file=sys.stderr)
        sys.exit(1)

    if not agents:
        print(f"No Bedrock agents found with name prefix '{AGENT_NAME_PREFIX}'.")
        return

    try:
        test_to_json_prompt = load_test_to_json_prompt()
        test_output_schema = get_test_output_schema()
        deduplicate_tests_prompt = load_deduplicate_tests_prompt()
        deduplicated_tests_schema = get_deduplicated_tests_schema()
    except Exception as e:
        print(f"Error loading prompts or schemas: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        om = OpenMetadataUtils()
        candidates = om.list_table_fqns_with_metadata()
        print("Candidates: ", candidates)
    except Exception as e:
        print(f"Error listing OpenMetadata tables with metadata: {e}", file=sys.stderr)
        sys.exit(1)

    if not candidates:
        print("No tables with metadata found in OpenMetadata.", file=sys.stderr)
        sys.exit(1)

    table_fqn = random.choice(candidates)
    table_name_key = table_name_key_from_fqn(table_fqn)
    print(f"Selected table FQN: {table_fqn}")
    print(f"Table key (prompt / data-tests.yaml): {table_name_key}")

    try:
        prompt = build_prompt_with_metadata(table_fqn, table_name_key)
    except Exception as e:
        print(f"Error fetching table metadata or building prompt: {e}", file=sys.stderr)
        sys.exit(1)

    # Resolve owner once (recommended from Git or default)
    print(f"Starting to resolve owner for table {table_name_key}")
    try:
        git_utils = GitUtils()
        result = git_utils.recommend_pr_owner(search_string=table_name_key, branch="master", repo="bi")
        owner_value = result["name"] if result else DEFAULT_OWNER
    except Exception:
        git_utils = GitUtils()
        owner_value = DEFAULT_OWNER
    print(f"Owner: {owner_value}")

    print(f"Found {len(agents)} agent(s) with name prefix '{AGENT_NAME_PREFIX}'.")
    print("Invoking each agent with the test-generation prompt, then model for structured JSON.\n")

    collected: list[tuple[dict, str]] = []

    for a in agents:
        agent_id = a.get("agentId", "")
        name = a.get("agentName", "")
        print(f"--- Agent: {name} ({agent_id}) ---")

        alias_id = get_agent_alias_id(agent_id)
        if not alias_id:
            print(f"  Skip: no PREPARED alias for agent {agent_id}\n")
            continue

        try:
            response_text = invoke_agent(agent_id, alias_id, prompt)
            print("Agent response (raw):")
            print(response_text)
            print()

            # Call model to turn agent output into a structured JSON
            result_json_str = invoke_bedrock_model(
                model_id=TEST_TO_JSON_MODEL_ID,
                system_prompt=test_to_json_prompt,
                output_schema=test_output_schema,
                user_message=response_text,
            )
            structured = json.loads(result_json_str)
            print("Structured output (test_name, test_description, test_query, expected_result):")
            print(json.dumps(structured, indent=2))

            if (
                "error" not in result_json_str.lower()
                and "cannot" not in result_json_str.lower()
                and "sample" not in structured["test_name"].lower()
            ):
                collected.append((structured, name))

        except Exception as e:
            print(f"  Invoke failed: {e}", file=sys.stderr)
        print()

    if not collected:
        print("No tests collected from agents; nothing to write to data-tests.yaml.")
        return

    existing_yaml_tests = load_existing_tests_from_data_tests_yaml(table_name_key, args.yaml_path, git_utils)

    try:
        deduplicated = deduplicate_tests_via_bedrock(
            collected,
            existing_yaml_tests,
            system_prompt=deduplicate_tests_prompt,
            model_id=TEST_TO_JSON_MODEL_ID,
            output_schema=deduplicated_tests_schema,
        )
    except Exception as e:
        print(f"Deduplication failed: {e}", file=sys.stderr)
        sys.exit(1)

    print("Deduplicated tests:")
    print(json.dumps(deduplicated, indent=2))
    create_pr_with_updated_tests(
        deduplicated,
        owner=owner_value,
        table_name_key=table_name_key,
        yaml_repo_path=args.yaml_path,
        git_utils=git_utils,
    )


if __name__ == "__main__":
    main()
