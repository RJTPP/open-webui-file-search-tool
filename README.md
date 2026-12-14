# 📂 File Search Tool for Open WebUI

A read-only [Open WebUI](https://openwebui.com/t/rjtpp/file_search_tool) tool that lets a model **list folders, find files, search text inside files and read files** on the Open WebUI server, only inside folders an admin allows.

Version 1.0 is a full rewrite. The 0.0.x tool had eight commands and a shared "current folder"; see [Upgrading from 0.0.x](#upgrading-from-00x).

## What the model can do

| Tool | What it does |
| --- | --- |
| `files_list(path, depth)` | Shows a folder as a tree. Folders end with `/`, files show their size. With no path, it shows the allowed folders. |
| `files_find(pattern, path, max_results)` | Finds files and folders by name with a glob such as `*.md` or `report*`, or by path with `docs/**/*.py`. Not case-sensitive. |
| `files_search(query, path, file_pattern, regex, case_sensitive, context_lines, max_results)` | Searches inside a file or a whole folder, like `grep`. Plain text by default; regular expressions are optional. Returns matching lines with line numbers and context, grouped by file. |
| `files_read(path, start_line, end_line)` | Reads a text file with line numbers, up to 2,000 lines at a time. Long files come in parts, and each reply says how to read the next part. |

Every path starts with the name of an allowed folder, for example `docs/reports/q1.md`.

All output is plain text the model can read easily. Every limit that cuts a result short says so and names the call that gets the rest. Each file the model reads also appears as a source in the chat.

## Setup

1. In Open WebUI, go to **Workspace → Tools**, then add the tool from [openwebui.com](https://openwebui.com/t/rjtpp/file_search_tool) or paste in `tool.py`.
2. Open the tool's **Valves** and set **ROOTS** to the folders it may read, one per line:
   ```
   docs=/srv/shared/docs
   projects=/home/me/projects
   ```
   A folder without a name uses its own folder name. Nothing is reachable until ROOTS is set.
   The whole disk (`/`) and system folders are refused, so list the specific folders the model needs.
3. Enable the tool for a model (**Workspace → Models**) or in a chat (the **+** menu).

Open WebUI installs the [`regex`](https://pypi.org/project/regex/) package for it, from the `requirements` line. It is used only for regular-expression search, so that a slow pattern can be stopped.

### Valves

| Valve | Default | Meaning |
| --- | --- | --- |
| `ROOTS` | *(empty)* | Folders the model may read. Use `name=/path`, one per line or separated by commas. `/` and system folders are refused. |
| `ADMIN_ONLY` | on | Only admins can use the tool. Turn it off to let every user with access to the tool use it. |
| `SHOW_HIDDEN` | off | Include names starting with `.` when listing, finding and searching. Secrets stay hidden either way. |
| `EXTRA_HIDDEN` | *(empty)* | More names to hide completely, like secrets (globs allowed). |
| `EXTRA_IGNORED` | *(empty)* | More names to skip while listing, finding and searching. They can still be opened directly. |
| `MAX_OUTPUT_CHARS` | 30000 | Most characters one call returns. |
| `TIME_LIMIT_SECONDS` | 15 | Most seconds one call may spend walking folders or searching. |

## Safety

The tool reads files on the server that runs Open WebUI, so it is built to stay inside the folders you allow:

- **Allowed folders only.** Every path is resolved to its real location on disk, and it must stay inside its allowed folder. The check compares whole folder names, so `/srv/docs_private` is not inside `/srv/docs`. `..` is refused, and any error while checking a path denies access.
- **System folders are always blocked.** `/proc`, `/sys` and `/dev` look like ordinary files but expose the server itself. For example, `/proc/self/environ` holds Open WebUI's environment variables, which often include API keys. The whole disk (`/`) can't be an allowed folder either.
- **Links.** Linked folders are never followed while listing or searching. A link to a file counts only if the file it points to is inside the same allowed folder.
- **Only regular files are opened.** Devices and pipes are refused, and the file is checked again after opening, in case it was swapped in between.
- **Secrets are always hidden** from every command, matched without regard to letter case. That covers `.env` files, private keys and certificates (`*.key`, `*.pem`, `id_rsa`, …), `credentials`, `.netrc`, `.npmrc`, password databases, Open WebUI's `.webui_secret_key`, and folders such as `.ssh`, `.gnupg`, `.aws` and `.kube`. Add more with `EXTRA_HIDDEN`.
- **Noise is skipped** while listing and searching: `.git`, `node_modules`, virtual environments, caches and build folders.
- **Limits.** Large files are skipped by search (over 5 MB) or refused by read (over 20 MB). Binary files are skipped. Searches stop after a time limit or 100,000 entries. Regular expressions run with a timeout, and plain-text search is the default.
- **The server stays responsive.** File work runs in a background thread, so a big search doesn't freeze other users' chats.
- **Admins only by default.**
- **File content is marked as data.** Text from files (reads and search results) is wrapped as file data, not instructions, to make prompt injection from a file less likely.

Limitations to be aware of:

- **Tool Sandbox:** keep Open WebUI's **Tool Sandbox turned off** for this tool. Sandboxed tools run in a separate worker that, as far as the documentation and source show, has no access to the server's files, so the tool is not expected to work there. This is untested.
- **Hard links:** these are real names for the same file and cannot be told apart. Don't allow folders that untrusted users can write to.
- **Valve access:** anyone with write access to the tool can change its Valves, including ROOTS. Keep write access to admins.
- **Windows:** has not been tested.

## Upgrading from 0.0.x

1.0 replaces all the old commands (`get_current_dir`, `change_dir`, `list_file_paths`, `search_file_name`, `get_path_type`, `get_exclude_paths`, `read_file`, `search_file_lines`) with the four above. There is no "current folder" any more: every call names its path, starting with an allowed folder.

The `BASE_DIR` and `EXCLUDE_PATHS` valves are replaced by `ROOTS`, which allows folders rather than excluding them. Set ROOTS after upgrading, or the tool will refuse to run.

## 🛠️ Development

`tool.py` is the whole tool; Open WebUI needs a single file. The tests run without Open WebUI, using a small stand-in (`tests/owui_standin.py`). The stand-in builds the tool descriptions the model sees, and calls the tool the way Open WebUI's loader does.

```bash
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python pydantic regex
.venv/bin/python -m unittest
```

Open WebUI runs on Python 3.11 and 3.12.

## 📜 License

This project is released under the [MIT License](LICENSE).
