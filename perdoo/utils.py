__all__ = [
    "SEPARATOR_CHARS",
    "display",
    "flatten_dict",
    "is_same_path",
    "list_files",
    "remove_directory_entries",
    "sanitize",
]

import re
from pathlib import Path, PurePath
from typing import Any, Literal

from msgspec import to_builtins
from natsort import humansorted, ns
from rich.markup import escape
from rich.panel import Panel
from shortbox import Comic
from shortbox.metadata import Metadata

from perdoo.console import CONSOLE


def list_files(path: Path, *extensions: str) -> list[Path]:
    files = []
    for file in path.iterdir():
        if file.is_file():
            if not file.name.startswith(".") and (
                not extensions or file.suffix.lower() in extensions
            ):
                files.append(file)
        elif file.is_dir():
            files.extend(list_files(file, *extensions))
    return humansorted(files, alg=ns.NA | ns.G | ns.P)


def flatten_dict(content: dict[str, Any], parent_key: str = "") -> dict[str, Any]:
    items = {}
    for key, value in content.items():
        new_key = f"{parent_key}.{key}" if parent_key else key
        if isinstance(value, dict):
            items.update(flatten_dict(content=value, parent_key=new_key))
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            for index, entry in enumerate(value):
                items.update(flatten_dict(content=entry, parent_key=f"{new_key}[{index}]"))
        else:
            items[new_key] = value
    return dict(humansorted(items.items(), alg=ns.NA | ns.G))


def display(data: Metadata, title: str | None = None) -> None:
    def encoder(obj: object) -> object:
        return str(obj) if isinstance(obj, Path) else obj

    title = title or type(data).__name__
    data_dict = flatten_dict(content=to_builtins(data, enc_hook=encoder))
    data_vals = [
        f"[repr.attrib_name]{k}[/]: [repr.attrib_value]{'' if v is None else escape(str(v))}[/]"
        for k, v in data_dict.items()
    ]

    CONSOLE.print(Panel.fit("\n".join(data_vals), title=title))


SEPARATOR_CHARS = "-_. "
_DECIMAL_PLACEHOLDER = "\0"


def sanitize(value: str | int | None, seperator: Literal["-", "_", ".", " "]) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    text = re.sub(r"(?<=\d)\.(?=\d)", _DECIMAL_PLACEHOLDER, text)
    for char in SEPARATOR_CHARS:
        text = text.replace(char, " ")
    text = "".join(char for char in text if char.isalnum() or char in f" &!{_DECIMAL_PLACEHOLDER}")
    text = text.replace(_DECIMAL_PLACEHOLDER, ".")
    text = " ".join(text.split())
    return text.replace(" ", seperator) or None


def is_same_path(left: PurePath, right: PurePath) -> bool:
    return left.parent == right.parent and left.name == right.name


def remove_directory_entries(comic: Comic) -> list[str]:
    removed = [name for name in comic.list_filenames() if name.endswith("/")]
    for name in removed:
        comic.remove_file(filename=name)
    return removed
