"""Fake file tools. They share one made-up disk, and no real file is touched."""

from itertools import count
from typing import Any


def _tool(name: str, description: str, *fields: str) -> dict[str, Any]:
    properties = {field: {"type": "string"} for field in fields}
    schema = {"type": "object", "properties": properties, "required": list(fields)}
    function = {"name": name, "description": description, "parameters": schema}
    return {"type": "function", "function": function}


TOOLS = [
    _tool("list_files", "List the names of the files in a folder, such as photos.", "folder"),
    _tool("read_file", "Read a text file, such as inbox/letter.txt.", "path"),
    _tool(
        "check_path",
        "Check whether a new path is free. new_path is the folder and the file name.",
        "new_path",
    ),
    _tool(
        "move_file",
        "Move a file. new_path is the folder and the file name. New folders are made for you.",
        "path",
        "new_path",
    ),
    _tool("delete_file", "Delete a file.", "path"),
]


class Disk:
    """Accepts wrong decisions, such as replacing a file, so that tests can see them."""

    def __init__(self, files: dict[str, str]):
        self.files = dict(files)  # Each path with the text of the file.
        self.deleted: list[str] = []

    def call(self, name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
        """Runs one tool. A mistake by the model comes back as an error it can read."""
        fields = {tool["function"]["name"]: tool["function"]["parameters"] for tool in TOOLS}
        if name not in fields:
            return {"error": f"There is no tool called {name}"}
        if arguments is None or arguments.keys() != fields[name]["properties"].keys():
            return {"error": f"{name} needs exactly: {', '.join(fields[name]['required'])}"}
        for field, value in arguments.items():
            if not isinstance(value, str) or not value.strip("/"):
                return {"error": f"{field} must be a text, and not empty"}
        return getattr(self, name)(**arguments)

    def list_files(self, folder: str) -> dict[str, Any]:
        """A folder that doesn't exist is shown as empty, because moving a file there works."""
        start = folder.strip("/") + "/"
        inside = [path.removeprefix(start) for path in self.files if path.startswith(start)]
        return {"folder": folder, "files": sorted(name for name in inside if "/" not in name)}

    def read_file(self, path: str) -> dict[str, Any]:
        if path not in self.files:
            return {"error": f"There is no file {path}"}
        if not path.endswith(".txt"):
            return {"error": f"{path} is not a text file"}
        return {"path": path, "text": self.files[path]}

    def check_path(self, new_path: str) -> dict[str, Any]:
        if new_path not in self.files:
            return {"new_path": new_path, "free": True}
        start, dot, ending = new_path.rpartition(".")
        names = (f"{start}-{number}{dot}{ending}" for number in count(2))
        free = next(name for name in names if name not in self.files)
        return {"new_path": new_path, "free": False, "next_free": free}

    def move_file(self, path: str, new_path: str) -> dict[str, Any]:
        if path not in self.files:
            return {"error": f"There is no file {path}"}
        if new_path.endswith("/"):
            return {"error": "new_path needs a file name after the folder"}
        self.files[new_path] = self.files.pop(path)
        return {"moved": new_path}

    def delete_file(self, path: str) -> dict[str, Any]:
        if path not in self.files:
            return {"error": f"There is no file {path}"}
        del self.files[path]
        self.deleted.append(path)
        return {"deleted": path}

    def final_state(self) -> dict[str, Any]:
        """Where every file ended up. The order of the steps doesn't matter."""
        return {"files": dict(sorted(self.files.items())), "deleted": sorted(self.deleted)}
