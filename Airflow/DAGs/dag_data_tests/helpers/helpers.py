"""
Helpers for running data-test queries against Redshift and logging results.
"""

from logging import Logger

from airflow.exceptions import AirflowException
from airflow.providers.postgres.hooks.postgres import PostgresHook


def run_data_test(
    test_query: str,
    expected_result: str,
    logger: Logger,
    postgres_conn_id: str,
    **kwargs,
) -> None:
    """
    Run a single data-test query against Redshift and log the result.

    Args:
        test_query: SQL query from the test definition in data-tests.yaml.
        expected_result: "empty" if a passing run returns zero rows; "not empty" if at least one.
        logger: Logger instance for the DAG.
        postgres_conn_id: Airflow Connection id (Postgres / Redshift).
        **kwargs: Airflow context; must contain 'task_instance'.
    """
    logger.info("run_data_test started")
    logger.info(f"Running test query: {test_query}")

    hook = PostgresHook(postgres_conn_id=postgres_conn_id)
    df = hook.get_pandas_df(sql=test_query)

    is_empty = df is None or df.empty
    row_count = 0 if df is None or df.empty else len(df)

    logger.info("Query result:")
    if df is not None and not df.empty:
        result_str = df.to_string()
        logger.info(result_str)
    else:
        logger.info("(empty result set)")

    if expected_result == "empty":
        if not is_empty:
            raise AirflowException(f"Expected empty result but query returned {row_count} row(s)")
    elif expected_result == "not empty":
        if is_empty:
            raise AirflowException("Expected non-empty result but query returned 0 rows")
    else:
        raise AirflowException(f"Invalid expected_result {expected_result!r}; must be 'empty' or 'not empty'")

    logger.info("run_data_test finished")
