"""The owner's settings file, in TOML:

    hidden_folders = ['D:\\private', 'D:\\clients\\secret']

Single quotes keep the backslashes as they are."""

from __future__ import annotations

import ntpath
import tomllib
from dataclasses import dataclass
from pathlib import Path

from zalo_bridge.ports import Agent


@dataclass(frozen=True)
class Settings:
    hidden_folders: tuple[str, ...] = ()

    def hides(self, folder: str) -> bool:
        """True for a hidden folder and all inside it. An unknown folder may be a hidden one."""
        if not self.hidden_folders:
            return False
        if not folder:
            return True
        inner = _plain(folder)
        return any((inner + "\\").startswith(_plain(hidden).rstrip("\\") + "\\") for hidden in self.hidden_folders)

    def hides_agent(self, agent: Agent) -> bool:
        """By the folder of its pane, and by the one where its program runs now."""
        return self.hides(agent.folder) or self.hides(agent.foreground_folder or agent.folder)


def read_settings(path: Path) -> Settings:
    """No file means no hidden folders. Raises OSError, and ValueError for anything not understood:
    better not to start than to show a folder the owner wanted hidden."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return Settings()
    except ValueError as error:
        raise ValueError(f"{path}: {error}. Put folders in single quotes: 'D:\\private'") from None
    unknown = set(data) - {"hidden_folders"}
    if unknown:
        raise ValueError(f"{path}: unknown setting {', '.join(sorted(unknown))}")
    folders = data.get("hidden_folders", [])
    if not isinstance(folders, list) or not all(_is_full_path(folder) for folder in folders):
        raise ValueError(f"{path}: hidden_folders must be a list of full paths, such as ['D:\\private']")
    return Settings(tuple(folders))


def _is_full_path(folder: object) -> bool:
    return isinstance(folder, str) and folder.isprintable() and bool(ntpath.splitdrive(folder)[0]) \
        and ntpath.isabs(folder)


def _plain(folder: str) -> str:
    """One spelling for each folder, as Windows ignores case and the kind of slash."""
    return ntpath.normcase(ntpath.normpath(folder.replace("/", "\\").removeprefix("\\\\?\\")))
