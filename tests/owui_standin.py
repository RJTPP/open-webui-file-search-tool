"""
A small stand-in for how Open WebUI loads and calls a Tool, so tool.py can be
checked without running Open WebUI.

It follows backend/open_webui/utils/tools.py on Open WebUI's main branch
(read December 2026):
  - get_functions_from_tool: public callables of the Tools instance, except classes
  - parse_description / parse_docstring: the description is the docstring text
    before the first `:param`/`:return`; each `:param name:` line describes one argument
  - convert_function_to_pydantic_model: type hints and defaults become the schema
  - get_tools: valves are rebuilt on the instance before each call, parameters
    starting with `__` are removed from the schema, reserved arguments are
    passed by name, and string numbers are coerced to int
This is a re-implementation from reading that code, not a copy of it.
"""

import ast
import inspect
import re
from typing import Any, get_args, get_type_hints

from pydantic import Field, create_model


def parse_frontmatter(source: str) -> dict[str, str]:
    """`key: value` lines of the module docstring, as Open WebUI reads them."""
    doc = ast.get_docstring(ast.parse(source)) or ""
    meta = {}
    for line in doc.splitlines():
        m = re.match(r"^\s*([a-z_]+)\s*:\s*(.+?)\s*$", line)
        if m:
            meta[m.group(1)] = m.group(2)
    return meta


def get_functions_from_tool(tool: object):
    return [
        getattr(tool, name)
        for name in dir(tool)
        if callable(getattr(tool, name)) and not name.startswith("_") and not inspect.isclass(getattr(tool, name))
    ]


def parse_description(docstring):
    if not docstring:
        return ""
    lines = []
    for line in (l.strip() for l in docstring.strip().split("\n")):
        if line.startswith(":param") or line.startswith(":return"):
            break
        lines.append(line)
    return "\n".join(lines)


def parse_param_docs(docstring):
    if not docstring:
        return {}
    pattern = re.compile(r":param (\w+):\s*(.*)")
    out, current = {}, None
    for line in docstring.splitlines():
        line = line.strip()
        m = pattern.match(line)
        if m:
            name, text = m.groups()
            current = None if name.startswith("__") else name
            if current:
                out[current] = text
            continue
        if line.startswith(":"):
            current = None
            continue
        if current and line:
            out[current] = "\n".join(filter(None, [out[current], line]))
    return out


def tool_spec(func) -> dict:
    """The OpenAI-style function spec Open WebUI would send to the model."""
    hints = get_type_hints(func)
    sig = inspect.signature(func)
    docs = parse_param_docs(func.__doc__)
    fields = {}
    for name, param in sig.parameters.items():
        hint = hints.get(name, Any)
        default = param.default if param.default is not param.empty else ...
        fields[name] = (hint, Field(default, description=docs[name]) if name in docs else default)
    model = create_model(func.__name__, **fields)
    schema = model.model_json_schema()
    props = {k: v for k, v in schema.get("properties", {}).items() if not k.startswith("__")}
    for v in props.values():
        v.pop("title", None)
        if "anyOf" in v:  # Optional[X] -> X
            non_null = [t for t in v["anyOf"] if t.get("type") != "null"]
            if len(non_null) == 1:
                v.update(non_null[0])
                del v["anyOf"]
        if v.get("default", 0) is None:
            del v["default"]
    required = [r for r in schema.get("required", []) if not r.startswith("__")]
    desc = re.split(":(param|return)", func.__doc__ or "", maxsplit=1)[0].strip() or func.__name__
    return {"name": func.__name__, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": required}}


class Events:
    """Collects what the tool sends through __event_emitter__."""

    def __init__(self):
        self.items = []

    async def __call__(self, event):
        self.items.append(event)

    def of(self, kind):
        return [e["data"] for e in self.items if e.get("type") == kind]


def _coerce(func, kwargs):
    hints = get_type_hints(func)
    sig = inspect.signature(func)
    for name, value in list(kwargs.items()):
        if name not in sig.parameters or value is None:
            continue
        ann = hints.get(name, sig.parameters[name].annotation)
        args = set(get_args(ann))
        if isinstance(value, str) and (ann is int or args == {int, type(None)}):
            kwargs[name] = int(value)
        elif isinstance(value, (int, float)) and not isinstance(value, bool) and (ann is str or args == {str, type(None)}):
            kwargs[name] = str(value)
    return kwargs


async def call_tool(tool, name: str, args: dict, *, user=None, valves: dict | None = None, events: Events | None = None):
    """Calls one tool method the way Open WebUI does, returning its result."""
    if valves is not None:
        tool.valves = tool.Valves(**valves)
    func = getattr(tool, name)
    extra = {"__user__": user if user is not None else {"id": "u1", "role": "admin", "name": "Admin"},
             "__event_emitter__": events or Events(), "__id__": "file_search"}
    sig = inspect.signature(func)
    extra = {k: v for k, v in extra.items() if k in sig.parameters}
    return await func(**_coerce(func, dict(args)), **extra)
