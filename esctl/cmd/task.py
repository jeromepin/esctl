import argparse
import datetime as dt
from typing import Any

from elastic_transport import ObjectApiResponse
from typing_extensions import override

from esctl.commands import EsctlAction, EsctlLister, EsctlShowJson, ListerResult
from esctl.formatter import JSONToCliffFormatter

# Node IDs, so task IDs, can start with a dash, which argparse reads as an option
TASK_ID_HELP = "The task ID, like `oTUltX4IQMOUUVeiohTt8A:12345`. When it starts with `-`, put it last, after `--`"


class TaskList(EsctlLister):
    """Returns a list of tasks."""

    @override
    def take_action(self, parsed_args: argparse.Namespace) -> ListerResult:
        with self.preview_api():
            response = self.es.tasks.list(
                actions=parsed_args.actions,
                detailed=parsed_args.detailed,
                parent_task_id=parsed_args.parent_task_id,
            )

        tasks = self.transform(response.get("nodes"))

        return JSONToCliffFormatter(tasks).format_for_lister(
            columns=[
                ("name"),
                ("node"),
                ("id"),
                ("type"),
                ("action"),
                ("start_time_human_readable"),
                ("running_time_in_nanos"),
                ("parent_task_id"),
                ("cancellable"),
                ("headers"),
            ],
        )

    def convert_timestamp_in_ms_to_human_readable(self, time_in_ms: int) -> str:
        # Integer arithmetic: going through float seconds loses milliseconds
        seconds, milliseconds = divmod(time_in_ms, 1000)
        start = dt.datetime.fromtimestamp(seconds, tz=dt.UTC)
        return f"{start:%Y-%m-%d %H:%M:%S}.{milliseconds:03d}"

    def transform(self, nodes: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
        tasks = []

        for node_definition in nodes.values():
            for task_name, task in node_definition["tasks"].items():
                task["name"] = task_name

                if "parent_task_id" not in task:
                    task["parent_task_id"] = ""

                task["start_time_human_readable"] = self.convert_timestamp_in_ms_to_human_readable(
                    task.get("start_time_in_millis"),
                )

                tasks.append(task)

        return tasks

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument(
            "--actions",
            help="A comma-separated list of actions that should be returned",
        )
        parser.add_argument(
            "--detailed",
            help="Return detailed task information (default: false)",
            action="store_true",
            default=False,
        )
        parser.add_argument(
            "--parent_task_id",
            help="Return tasks with specified parent task id (node_id:task_number)",
        )

        return parser


class TaskCancel(EsctlAction):
    """Cancel a task, the tasks matching --actions or --nodes, or every task with --all. Only cancellable tasks stop."""

    @override
    def perform(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        # Without a filter, the API cancels every cancellable task of the cluster: an empty `$ID` in a script must not do that
        if not (parsed_args.task_id or parsed_args.actions or parsed_args.nodes or parsed_args.all):
            msg = "Give a task ID, --actions or --nodes, or --all to cancel every cancellable task of the cluster"
            raise ValueError(msg)

        with self.preview_api():
            return self.es.tasks.cancel(
                task_id=parsed_args.task_id, actions=parsed_args.actions, nodes=parsed_args.nodes
            )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("task_id", nargs="?", help=TASK_ID_HELP)
        parser.add_argument(
            "--actions", help="Comma-separated list or wildcard expression of the actions of the tasks to cancel"
        )
        parser.add_argument("--nodes", help="Comma-separated list of the node IDs or names of the tasks to cancel")
        parser.add_argument(
            "--all", action="store_true", help="Cancel every cancellable task of the cluster when no filter is given"
        )
        return parser


class TaskShow(EsctlShowJson):
    """Show a task: its status, its progress, and its result once completed (for tasks run with `wait_for_completion=false`)."""

    @override
    def fetch(self, parsed_args: argparse.Namespace) -> ObjectApiResponse[Any]:
        with self.preview_api():
            return self.es.tasks.get(
                task_id=parsed_args.task_id,
                wait_for_completion=parsed_args.wait_for_completion or None,
                timeout=parsed_args.timeout,
            )

    @override
    def get_parser(self, prog_name: str) -> argparse.ArgumentParser:
        parser = super().get_parser(prog_name)
        parser.add_argument("task_id", help=TASK_ID_HELP)
        parser.add_argument("--wait-for-completion", action="store_true", help="Wait for the task to complete")
        parser.add_argument("--timeout", help="How long to wait for the task to complete, like `30s`")
        return parser
