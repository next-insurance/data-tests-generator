## DAG Name

dag_data_tests

#### Purpose

This DAG is generated from the tests defined in `data-tests.yaml` in this directory (also written by `Tools/tests-generator`). For each YAML test with a valid `expected_result`, it creates one **PythonOperator** inside that table's **TaskGroup**; the callable runs `test_query` against Redshift via `run_data_test`. Child task ids are the test's `test_name`, sanitized (e.g. spaces to underscores), and prefixed with the group id so they are unique across tables.

The task **fails** when the query result set does not match `expected_result`:

- **`empty`**: a passing run must return **zero** rows (typical violation-finding queries).
- **`not empty`**: a passing run must return **at least one** row.

Tests whose `expected_result` is missing or not exactly `empty` or `not empty` are **skipped** at DAG parse time (a warning is logged per skipped test).

#### Source of truth

The list of tests and their definitions is maintained in:

- `Airflow/DAGs/dag_data_tests/data-tests.yaml`

Each top-level YAML key is a **table** (FQN-style name). Each table has its own **TaskGroup**; inside the group, each eligible test is one **PythonOperator** task. The full task id is prefixed with the group id (e.g. `reporting.vw_all_payments.valid_charge_date` in the UI). All groups fan out in parallel from `start_dag` (**EmptyOperator**); tasks inside a group also run in parallel with each other.

Tables with no valid tests (after skipping invalid `expected_result` rows) do not get a TaskGroup.

#### Schedule

None (manual or externally triggered).

#### Airflow Connection

Tasks use `PostgresHook` with an Airflow **Connection** (Postgres-compatible; Redshift). By default the DAG uses connection id `redshift_<environment>` where `<environment>` is the `environment` Airflow Variable (e.g. `redshift_stg`, `redshift_prod`). Override with Airflow Variable **`data_tests_redshift_conn_id`** if your Connection uses another `conn_id`.
