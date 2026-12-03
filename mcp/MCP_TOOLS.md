# Universal PC MCP — Tool Catalog

Version 1.0.0 · 181 tools in 16 groups. Generated 2026-11-30T13:32:49.053Z.

## Result envelope

Every tool returns the same structured shape (also sent as `structuredContent`):

```json
{
  "success": true,
  "task_id": null,
  "result": {},
  "stdout": "",
  "stderr": "",
  "exit_code": 0,
  "duration_ms": 0,
  "error_code": null,
  "error_message": null,
  "artifacts": [],
  "truncated": false,
  "next_cursor": null
}
```

Pagination: tools that can return large data accept `offset`/`limit` (tasks) or `start_line`/`max_lines` (files) and return `truncated` + `next_cursor`.

## Conventions

- Paths must be absolute (or relative to the current working directory) and inside configured `roots`.
- Long operations accept `background=true` / return a `task_id`; poll `get_task_status` and `get_task_output`.
- Read-only tools carry `readOnlyHint: true`; destructive tools carry `destructiveHint: true` and are audited.
- Every mutating call is written to `state/audit.jsonl` (secrets redacted).

## artifacts (5)

| Tool | Description | Required parameters |
|---|---|---|
| `get_task_artifacts` | List artifacts recorded for a task. | `task_id` |
| `list_artifacts` | List stored artifacts (screenshots, logs, reports, downloads). | — |
| `read_artifact` | Read an artifact by id (text or base64). | `artifact_id` |
| `save_artifact` | Store a file or base64 payload as an artifact. | — |
| `validate_artifact` | Validate an artifact or file: exists, non-empty, hash, JSON/PNG/ZIP sanity checks. | — |

Full JSON Schema for each tool: call `describe_command {name}`.

## browser (16)

| Tool | Description | Required parameters |
|---|---|---|
| `browser_accessibility_tree` | Get the accessibility tree (CDP) of the page for robust element discovery. | — |
| `browser_click` | Click an element by CSS selector or visible text. | — |
| `browser_close_tab` | Close a browser tab. | — |
| `browser_console_logs` | Get captured browser console messages. | — |
| `browser_download` | Download a URL or click a selector and save the downloaded file as an artifact. | — |
| `browser_execute_js` | Evaluate JavaScript in the page context and return the result. | `expression` |
| `browser_get_dom` | Get the DOM HTML (full page or one selector). | — |
| `browser_get_page` | Get page URL, title and visible text. | — |
| `browser_list_tabs` | List open browser tabs. | — |
| `browser_navigate` | Navigate the active (or given) tab to a URL. | `url` |
| `browser_network_logs` | Get captured network requests/responses. | — |
| `browser_open` | Open a new browser tab (isolated automation profile) and optionally navigate to a URL. | — |
| `browser_screenshot` | Take a screenshot of the page and return it as an MCP image. | — |
| `browser_scroll` | Scroll the page by pixels (positive = down). | — |
| `browser_type` | Type into an input field (optionally submit with Enter). | `selector`, `text` |
| `browser_wait` | Wait for a selector, a load state, or a fixed time. | — |

Full JSON Schema for each tool: call `describe_command {name}`.

## control (2)

| Tool | Description | Required parameters |
|---|---|---|
| `clear_emergency_stop` | Clear the kill switch so tools work again. | — |
| `emergency_stop` | STOP ALL: activate the kill switch, cancel every task, close terminals and the browser. | — |

Full JSON Schema for each tool: call `describe_command {name}`.

## debug (16)

| Tool | Description | Required parameters |
|---|---|---|
| `analyze_crash` | Analyze a crash log/stack trace and extract error type, message and frames. | — |
| `analyze_performance` | Sample system or process performance and summarize bottlenecks. | — |
| `attach_debugger` | Attach to a Node.js inspector (CDP) by ws_url or pid/port (default 9229). | — |
| `debugger_continue` | Resume execution. | — |
| `debugger_status` | State of the attached debugger. | — |
| `debugger_step` | Step over/into/out. | — |
| `inspect_callstack` | Call stack of the paused debugger. | — |
| `inspect_process` | Inspect a process: path, command line, threads, handles, window. | `pid` |
| `inspect_stacktrace` | Parse stack frames from text or a file. | — |
| `inspect_threads` | List debugger targets/threads (Node inspector exposes the main thread and workers). | — |
| `inspect_variables` | Variables in the paused frame scopes. | — |
| `profile_cpu` | Sample CPU usage of a process over time. | `pid` |
| `profile_gpu` | GPU utilization via nvidia-smi (when present) and controller info. | — |
| `profile_memory` | Sample working set memory of a process over time. | `pid` |
| `remove_breakpoint` | Remove a breakpoint by id. | `breakpoint_id` |
| `set_breakpoint` | Set a breakpoint by script URL (or urlRegex) and line. | `line` |

Full JSON Schema for each tool: call `describe_command {name}`.

## desktop (22)

| Tool | Description | Required parameters |
|---|---|---|
| `capture_screen` | Capture the whole screen and return it as an MCP image. | — |
| `capture_window` | Capture a single window as an MCP image (PrintWindow with screen fallback). | — |
| `click_coordinates` | Click at screen coordinates (fallback when UI Automation is unavailable). | `x`, `y` |
| `click_element` | Click an element via UI Automation (InvokePattern, coordinate fallback). | — |
| `double_click` | Double-click at screen coordinates. | `x`, `y` |
| `drag_and_drop` | Drag from (x1,y1) to (x2,y2). | `x1`, `y1`, `x2`, `y2` |
| `focus_window` | Bring a window to the foreground. | — |
| `get_active_window` | Get the foreground window. | — |
| `get_element_value` | Read the ValuePattern value of a UI Automation element (e.g. an edit box). | — |
| `get_window_state` | Window state: title, rect, minimized, visible, foreground. | — |
| `inspect_ui_tree` | Inspect the UI Automation tree of a window (names, control types, automation ids, rects). | — |
| `launch_application` | Launch an application or document and return its pid. | `file` |
| `list_windows` | List visible top-level windows with handle, title, pid and rect. | — |
| `move_mouse` | Move the mouse cursor. | `x`, `y` |
| `move_window` | Move a window to (x,y). | `x`, `y` |
| `resize_window` | Resize a window. | `width`, `height` |
| `right_click` | Right-click at screen coordinates. | `x`, `y` |
| `scroll` | Scroll the mouse wheel at coordinates (positive = up, negative = down, in notches). | `x`, `y`, `delta` |
| `send_keys` | Send a raw SendKeys sequence (e.g. ^s, {ENTER}, %{F4}). | `keys` |
| `type_text` | Type text. With element criteria (automation_id/name/control_type) it sets the edit value via UI Automation; otherwise it sends keystrokes to the focused control. | `text` |
| `wait_for_element` | Wait until a UI Automation element appears. | — |
| `wait_for_window` | Wait until a window matching handle/pid/title appears. | — |

Full JSON Schema for each tool: call `describe_command {name}`.

## dev (7)

| Tool | Description | Required parameters |
|---|---|---|
| `build_project` | Build the project with its native toolchain. | — |
| `detect_project_type` | Detect project type by marker files (node, rust, python, go, dotnet, java, cpp). | — |
| `inspect_dependencies` | List declared dependencies for the detected project type. | — |
| `inspect_project` | Inspect a project: type, manifest, scripts, file counts, git state. | — |
| `install_dependencies` | Install project dependencies (npm/pnpm/yarn, pip, cargo, dotnet, go). | — |
| `run_project` | Run the project (background task by default so you can inspect output). | — |
| `stop_project` | Stop a running project by task_id, pid or port. | — |

Full JSON Schema for each tool: call `describe_command {name}`.

## discovery (9)

| Tool | Description | Required parameters |
|---|---|---|
| `describe_command` | Full description and JSON input schema of one tool. | `name` |
| `diagnose_error` | Explain an error code and suggest a fix. | `error_code` |
| `get_logs` | Read the audit log (all mutating calls and errors). | — |
| `get_metrics` | Per-tool call counts, error counts and timings. | — |
| `health_check` | Run real health checks: PowerShell, git, Python, roots writable, browser, tasks, disk. | — |
| `list_capabilities` | Server capabilities and enabled feature flags. | — |
| `list_commands` | List every tool this server exposes (name, group, short description). | — |
| `server_status` | Server runtime status: pid, uptime, transport, tasks, terminals, stop switch. | — |
| `system_info` | Hardware and OS summary. | — |

Full JSON Schema for each tool: call `describe_command {name}`.

## filesystem (24)

| Tool | Description | Required parameters |
|---|---|---|
| `apply_patch` | Apply a unified diff patch. Tries git apply first, then a built-in applier. Backs up touched files. | `patch` |
| `archive_files` | Create a zip or tar archive from files/directories. | `sources`, `destination` |
| `compare_files` | Compare two files: hashes plus textual diff when possible. | `path_a`, `path_b` |
| `copy_file` | Copy a file or directory. | `source`, `destination` |
| `create_directory` | Create a directory and any missing parents. | `path` |
| `create_file` | Create a new file. Fails if it already exists unless overwrite=true. | `path` |
| `delete_file` | Delete a file or directory (backed up first unless skip_backup=true). | `path` |
| `edit_file` | Replace old_string with new_string in a text file (exact match). Backs up before editing. | `path`, `old_string`, `new_string` |
| `extract_archive` | Extract a zip or tar archive into a directory. | `archive`, `destination` |
| `file_hash` | Compute a file hash (sha256, sha1, md5). | `path` |
| `file_info` | File metadata: size, timestamps, attributes, hash. | `path` |
| `get_directory_tree` | Return a hierarchical directory tree. | `path` |
| `list_directory` | List entries of a directory (type, size, mtime). | `path` |
| `list_drives` | List filesystem drives and their free/total space. | — |
| `list_files` | Recursively list files (optionally filtered by glob). | `path` |
| `move_file` | Move a file or directory to a new location. | `source`, `destination` |
| `read_file` | Read a text file with line pagination; binary files are returned as base64. | `path` |
| `read_file_range` | Read a byte range of a file. Returns text or base64. | `path` |
| `read_multiple_files` | Read several files in one call (per-file errors are reported individually). | `paths` |
| `rename_file` | Rename a file or directory (move within the same folder). | `source`, `destination` |
| `search_content` | Search file contents by regular expression. | `path`, `query` |
| `search_files` | Find files by glob pattern under a root directory. | `path`, `pattern` |
| `watch_directory` | Detect changes since the previous call (snapshot diff). Optionally watch for duration_ms. | `path` |
| `write_file` | Write text or base64 content to a file, creating parent directories. Backs up existing files. | `path` |

Full JSON Schema for each tool: call `describe_command {name}`.

## git (15)

| Tool | Description | Required parameters |
|---|---|---|
| `git_branch` | List local and remote branches. | — |
| `git_checkout` | Checkout a branch or ref. | `ref` |
| `git_clone` | Clone a repository. | `url`, `destination` |
| `git_commit` | Stage changes and commit (scans staged diff for secrets first). | `message` |
| `git_create_branch` | Create and checkout a new branch. | `name` |
| `git_diff` | Show working tree or staged diff. | — |
| `git_fetch` | Fetch from a remote. | — |
| `git_log` | Show recent commits. | — |
| `git_merge` | Merge a branch into the current branch. | `branch` |
| `git_pull` | Pull from a remote. | — |
| `git_push` | Push to a remote (checks for secrets in unpushed commits first). | — |
| `git_restore` | Restore files from HEAD or the index (backs up touched files). | — |
| `git_show` | Show a commit or object. | — |
| `git_stash` | Manage stashes: list, push, pop, apply, drop. | — |
| `git_status` | Show git status (porcelain + branch). | — |

Full JSON Schema for each tool: call `describe_command {name}`.

## mcp (7)

| Tool | Description | Required parameters |
|---|---|---|
| `check_server_health` | Connect to an external server and verify it responds. | `server` |
| `describe_server_tool` | Describe one tool of an external MCP server. | `server`, `tool` |
| `discover_mcp_servers` | Discover MCP servers from Claude/Codex/this server config files (does not start them). | — |
| `list_mcp_servers` | List configured external MCP servers and their connection status. | — |
| `list_server_tools` | Connect to an external MCP server and list its tools. | `server` |
| `refresh_tool_registry` | Drop cached external-server connections (reconnect on next use). | — |
| `route_tool_call` | Call a tool on another MCP server (e.g. Roblox Studio, Blender). | `server`, `tool` |

Full JSON Schema for each tool: call `describe_command {name}`.

## process (6)

| Tool | Description | Required parameters |
|---|---|---|
| `list_processes` | List running processes with CPU, memory and window title. | — |
| `process_info` | Detailed information about one process. | `pid` |
| `process_resources` | CPU percent, memory and uptime of a process (1s sample). | `pid` |
| `restart_process` | Restart a process using its original command line (best effort). | `pid` |
| `start_process` | Start an application or executable. | `file` |
| `stop_process` | Stop a process (graceful window close first, then forced). | `pid` |

Full JSON Schema for each tool: call `describe_command {name}`.

## recovery (3)

| Tool | Description | Required parameters |
|---|---|---|
| `create_backup` | Create a backup of a file or directory. | `path` |
| `list_backups` | List available backups. | — |
| `restore_backup` | Restore a backup by id (optionally to another path). | `backup_id` |

Full JSON Schema for each tool: call `describe_command {name}`.

## system (11)

| Tool | Description | Required parameters |
|---|---|---|
| `check_port` | Check whether a TCP port is open on a host. | `port` |
| `disk_usage` | Disk usage for all drives, optionally for a specific path. | — |
| `environment_info` | Selected environment variables and PATH entries. | — |
| `gpu_info` | GPU controllers and nvidia-smi output when available. | — |
| `hardware_info` | Motherboard, BIOS, CPU, RAM modules and physical disks. | — |
| `installed_programs` | Installed programs from the Windows uninstall registry. | — |
| `installed_sdk_versions` | Detect installed SDK/runtime versions (node, python, rust, git, dotnet, java, go, docker...). | — |
| `list_ports` | List TCP endpoints with owning process. | — |
| `list_services` | List Windows services (optionally filtered). | — |
| `service_status` | Status of a single Windows service. | `name` |
| `system_resources` | CPU, memory, top processes and drive usage. | — |

Full JSON Schema for each tool: call `describe_command {name}`.

## tasks (11)

| Tool | Description | Required parameters |
|---|---|---|
| `cancel_task` | Cancel a running task (kills its process tree). | `task_id` |
| `cleanup_task` | Delete a finished task and its logs. | `task_id` |
| `get_task_logs` | Combined stdout+stderr for a task. | `task_id` |
| `get_task_output` | Read task stdout/stderr with pagination. | `task_id` |
| `get_task_result` | Full task result: status, exit code, output tails, artifacts. | `task_id` |
| `get_task_status` | Status of one task. | `task_id` |
| `list_tasks` | List tasks with their status. | — |
| `pause_task` | Pause a running task (suspend its process). | `task_id` |
| `resume_task` | Resume a paused task. | `task_id` |
| `retry_task` | Re-run a finished task with the same command. | `task_id` |
| `start_task` | Start a background command and return its persistent task id. | `command` |

Full JSON Schema for each tool: call `describe_command {name}`.

## terminal (13)

| Tool | Description | Required parameters |
|---|---|---|
| `list_terminal_sessions` | List persistent terminal sessions. | — |
| `run_cmd` | Run a command through cmd.exe. | `command` |
| `run_command` | Run a shell command (PowerShell by default) with cwd, timeout, exit code, stdout/stderr. Use background=true for long jobs. | `command` |
| `run_node` | Run Node.js code (inline) or a JavaScript file. | — |
| `run_powershell` | Run a PowerShell script and return its output. | `script` |
| `run_python` | Run Python code (inline) or a Python file. | — |
| `run_rust` | Compile and run a Rust source file, or run cargo in a Rust project. | — |
| `start_terminal_session` | Start a persistent PowerShell or cmd session that keeps cwd/state between calls. | — |
| `terminal_close` | Close a terminal session (kills its process tree). | `session_id` |
| `terminal_interrupt` | Send Ctrl+C to a terminal session. | `session_id` |
| `terminal_read` | Read pending output from a terminal session. | `session_id` |
| `terminal_send` | Send a command to a persistent terminal session and wait for its output. | `session_id`, `command` |
| `terminal_status` | Status of one terminal session. | `session_id` |

Full JSON Schema for each tool: call `describe_command {name}`.

## testing (14)

| Tool | Description | Required parameters |
|---|---|---|
| `collect_coverage` | Run tests with coverage flags and return coverage output/files. | — |
| `collect_debug_artifacts` | Collect logs/screenshots/files for a task into the artifact store. | — |
| `compare_test_results` | Compare two test reports. | `report_a` |
| `get_test_report` | Get a stored test report (by id, task id, or latest). | — |
| `inspect_build_errors` | Run the build and extract structured error lines. | — |
| `reproduce_bug` | Run a command repeatedly and report whether the failure reproduces. | `command` |
| `run_benchmark` | Run a benchmark script (npm bench, cargo bench, pytest-benchmark). | — |
| `run_e2e_tests` | Run end-to-end tests (label=e2e). | — |
| `run_integration_tests` | Run integration tests (label=integration). | — |
| `run_linter` | Run the linter appropriate for the project. | — |
| `run_regression_tests` | Run tests twice and compare the results. | — |
| `run_tests` | Detect and run the project test suite; returns parsed summary and stores a report. | — |
| `run_typecheck` | Run a type checker (tsc --noEmit, mypy, cargo check). | — |
| `run_unit_tests` | Run unit tests (same detected runner, label=unit). | — |

Full JSON Schema for each tool: call `describe_command {name}`.
