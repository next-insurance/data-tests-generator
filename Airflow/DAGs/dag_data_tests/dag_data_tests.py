# #------------------------------------------------------------------------------------------#
# # library imports
# #------------------------------------------------------------------------------------------#
import json
import logging
import re
import yaml
from pathlib import Path

import pendulum
import datetime as dt

import boto3

# #------------------------------------------------------------------------------------------#
# # airflow operators
# #------------------------------------------------------------------------------------------#
from airflow import DAG
from airflow.models import Variable
from airflow.operators.empty import EmptyOperator
from airflow.operators.python import PythonOperator
from airflow.utils.task_group import TaskGroup

from airflow_root.dags.common_tags import TEAM_INFRA
from airflow_root.dags.dag_data_tests.helpers.helpers import run_data_test

# #------------------------------------------------------------------------------------------#
# # global vars
# #------------------------------------------------------------------------------------------#
_AWS_REGION = "us-west-2"
LOCAL_TIMEZONE = pendulum.timezone("UTC")
ENVIRONMENT = Variable.get("environment")
POSTGRES_CONN_ID = f"redshift_{ENVIRONMENT}"

DATA_TESTS_YAML = Path(__file__).resolve().parent / "data-tests.yaml"
EXPECTED_RESULT_ALLOWED = frozenset(("empty", "not empty"))
_PARSE_LOGGER = logging.getLogger(__name__)


def _load_tests_for_table_list(tests_list: list, table_key: str) -> list[dict]:
    """Parse test rows for one YAML table key; rows must have expected_result empty or not empty."""
    out: list[dict] = []
    for t in tests_list:
        if not isinstance(t, dict):
            continue
        name = t.get("test_name")
        if not name:
            continue
        exp = (t.get("expected_result") or "").strip()
        if exp not in EXPECTED_RESULT_ALLOWED:
            _PARSE_LOGGER.warning(
                "Skipping data test %r (table %r): expected_result must be 'empty' or 'not empty', got %r",
                name,
                table_key,
                t.get("expected_result"),
            )
            continue
        out.append(
            {
                "test_name": name,
                "test_query": t.get("test_query") or "",
                "expected_result": exp,
            }
        )
    return out


def _load_tests_by_table(yaml_path: Path) -> dict[str, list[dict]]:
    """Load all tables from data-tests.yaml; map table key -> list of test dicts (non-empty lists only)."""
    with open(yaml_path) as f:
        data = yaml.safe_load(f)
    if not data or not isinstance(data, dict):
        return {}
    result: dict[str, list[dict]] = {}
    for table_key, tests_list in data.items():
        if not isinstance(table_key, str) or not isinstance(tests_list, list):
            continue
        table_tests = _load_tests_for_table_list(tests_list, table_key)
        if table_tests:
            result[table_key] = table_tests
    return result


def _sanitize_airflow_id(raw: str, empty_fallback: str) -> str:
    """Convert a string to a valid Airflow task_id / TaskGroup group_id (alphanumeric, _, - only; no dots)."""
    sanitized = re.sub(r"[^a-zA-Z0-9_-]+", "_", raw).strip("_")
    return sanitized if sanitized else empty_fallback


def _ssm_get_parameter(name: str, with_decryption: bool = False) -> str:
    """Read a Parameter Store value (same region as bi_toolbox.ssm_utils)."""
    ssm = boto3.client("ssm", region_name=_AWS_REGION)
    parameter = ssm.get_parameter(Name=name, WithDecryption=with_decryption)
    return parameter["Parameter"]["Value"]


def _on_failure_callback(context):
    """Publish task failure message to the quality-tests SNS topic (ARN from SSM)."""
    try:
        topic_arn = _ssm_get_parameter("/bi/dev/quality-tests-sns-topic-arn")
        ti = context.get("task_instance")
        message = {
            "dag_id": ti.dag_id,
            "task_id": ti.task_id,
            "run_id": context.get("dag_run").run_id,
            "execution_date": str(context.get("execution_date")),
            "exception": str(context.get("exception", ""))[:500],
        }
        boto3.client("sns", region_name=_AWS_REGION).publish(
            TopicArn=topic_arn,
            Subject=f"Data tests failure: {ti.dag_id}.{ti.task_id}",
            Message=json.dumps(message, default=str, indent=2),
        )
    except Exception as e:
        # Do not fail the failure callback if SNS/SSM fails
        logging.getLogger(__name__).warning("Failed to send failure to SNS: %s", e)


default_args = {
    "owner": "insert your name",
    "start_date": dt.datetime(2020, 12, 16, tzinfo=LOCAL_TIMEZONE),
    "retries": 0,
    "depends_on_past": False,
    "retry_delay": dt.timedelta(seconds=5),
    "execution_timeout": dt.timedelta(hours=5),
}

# Load tests at parse time (when DAG file is loaded)
_TESTS_BY_TABLE = _load_tests_by_table(DATA_TESTS_YAML)

# #------------------------------------------------------------------------------------------#
# #  DAG Definition
# #------------------------------------------------------------------------------------------#

with DAG(
    Path(__file__).stem,
    default_args=default_args,
    max_active_runs=1,
    schedule=None,
    doc_md=(Path(__file__).parent / "README.md").resolve().read_text(),
    catchup=False,
    tags=[TEAM_INFRA],
) as dag:
    logger = logging.getLogger(dag.dag_id)

    # #------------------------------------------------------------------------------------------#
    # #  Dag Structure
    # #------------------------------------------------------------------------------------------#
    start_dag = EmptyOperator(task_id="start_dag")

    table_task_groups: list[TaskGroup] = []
    for table_key, tests in _TESTS_BY_TABLE.items():
        group_id = _sanitize_airflow_id(table_key, "table")
        with TaskGroup(group_id=group_id, tooltip=table_key) as table_tg:
            for t in tests:
                task_id = _sanitize_airflow_id(t["test_name"], "unnamed")
                PythonOperator(
                    task_id=task_id,
                    python_callable=run_data_test,
                    op_kwargs={
                        "test_query": t["test_query"],
                        "expected_result": t["expected_result"],
                        "logger": logger,
                        "postgres_conn_id": POSTGRES_CONN_ID,
                    },
                    on_failure_callback=_on_failure_callback,
                )
        table_task_groups.append(table_tg)

    # #------------------------------------------------------------------------------------------#
    # #  Dag Dependencies
    # #------------------------------------------------------------------------------------------#
    if table_task_groups:
        start_dag >> table_task_groups
