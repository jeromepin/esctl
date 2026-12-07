import sys
from typing import TYPE_CHECKING, TextIO, cast

from cliff.app import App
from cliff.commandmanager import CommandManager
from cliff.interactive import InteractiveApp as CliffInteractiveApp

if TYPE_CHECKING:
    from esctl.main import Esctl


class InteractiveApp(CliffInteractiveApp):
    """cliff's interactive shell, showing the current context in its prompt.

    Importing this module imports cmd2, which is slow and prints a readline warning when it can't enable tab completion:
    only import it when the shell starts.
    """

    def __init__(
        self,
        parent_app: App,
        command_manager: CommandManager,
        stdin: TextIO | None,
        stdout: TextIO | None,
        *,
        errexit: bool = False,
    ) -> None:
        # cmd2 runs the process arguments as shell commands: here they are esctl's own options, already parsed by cliff
        argv, sys.argv = sys.argv, sys.argv[:1]
        try:
            super().__init__(parent_app, command_manager, stdin, stdout, errexit=errexit)
        finally:
            sys.argv = argv
        # cliff leaves the prompt empty in batch/pipe mode
        if self.prompt:
            # No context when the configuration selects none: only local commands work then
            context = getattr(cast("Esctl", parent_app), "context", None)
            self.prompt = f"({parent_app.NAME} {context.name}) " if context is not None else f"({parent_app.NAME}) "
