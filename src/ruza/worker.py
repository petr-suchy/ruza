"""Linux queue transport. Only the final completed agent message is a report."""

import json
import os
import selectors
import subprocess

MAX_REPORT = 262144
MAX_LINE = 2 * 1024 * 1024
MAX_STREAM = 64 * 1024 * 1024
NOTICE = (b"\n\nReturn your complete report as your final assistant response. "
          b"Do not create task or report files or use .ai for handoff.\n")


def invalid_number(value):
    raise ValueError(value)


MAX_PROGRESS_LINES = 100
TURN_LABELS = {"turn.started": "Turn started", "turn.completed": "Turn completed",
               "turn.failed": "Turn failed", "error": "Error reported"}
ITEM_LABELS = {"command_execution": "Command", "mcp_tool_call": "MCP tool"}


class Events:
    def __init__(self, progress=None):
        self.progress = progress
        self.progress_lines = 0
        self.pending = bytearray()
        self.report = None
        self.error = None
        self.completed = False
        self.limit_exceeded = False
        self.stderr = bytearray()

    def feed(self, chunk):
        self.pending.extend(chunk)
        start = 0
        while not self.error:
            end = self.pending.find(b"\n", start)
            if (len(self.pending) if end < 0 else end) - start > MAX_LINE:
                self.error = "Codex event too large"
            elif end < 0:
                del self.pending[:start]
                return
            else:
                try:
                    event = json.loads(self.pending[start:end].decode(), parse_constant=invalid_number)
                    self.consume(event)
                except (ValueError, KeyError, TypeError, RecursionError):
                    self.error = "Malformed Codex event"
                start = end + 1
        self.pending.clear()

    def consume(self, event):
        kind = event["type"]
        if not isinstance(kind, str) or not kind:
            raise ValueError
        if kind in ("error", "turn.failed"):
            self.error = "Codex reported " + kind
        elif kind == "turn.completed":
            if self.completed:
                raise ValueError
            self.completed = True
        elif kind == "item.completed":
            item = event["item"]
            if self.completed or not isinstance(item["type"], str):
                raise ValueError
            if item["type"] == "agent_message":
                self.report = None
                text = item["text"]
                if not isinstance(text, str):
                    raise ValueError
                if len(text.encode()) > MAX_REPORT:
                    self.error = "Report exceeds 262144 bytes"
                elif text.strip():
                    self.report = text
        elif kind == "turn.started" and self.completed:
            raise ValueError

        if self.progress and self.progress_lines < MAX_PROGRESS_LINES:
            # Only emit fixed labels. Even tool names can contain private data.
            label = TURN_LABELS.get(kind)
            if kind in ("item.started", "item.completed"):
                item = event.get("item")
                if isinstance(item, dict) and isinstance(item.get("type"), str):
                    name = ITEM_LABELS.get(item["type"])
                    if name:
                        label = name + (" started" if kind == "item.started" else " completed")
            # Reserve the last line for the outcome of a long turn.
            if label and (self.progress_lines < MAX_PROGRESS_LINES - 1
                          or kind in ("turn.completed", "turn.failed", "error")):
                self.progress_lines += 1
                self.progress(label)

    def failure(self):
        if self.error:
            return self.error
        if self.pending or not self.completed:
            return "Incomplete Codex event stream"
        if not self.report:
            return "Missing or empty final response"
        return None


def execute(command, root, lock_fd, task, events):
    prompt = memoryview(task.encode() + NOTICE)
    # Drain both pipes while writing stdin. A full diagnostic pipe must never
    # prevent Codex from reading the remainder of a large task.
    with selectors.DefaultSelector() as selector, subprocess.Popen(
        command, cwd=root, shell=False, pass_fds=(lock_fd,), bufsize=0,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    ) as child:
        try:
            selector.register(child.stdin, selectors.EVENT_WRITE)
            for stream in (child.stdout, child.stderr):
                selector.register(stream, selectors.EVENT_READ)
            total = 0
            while selector.get_map():
                for key, _ in selector.select():
                    stream = key.fileobj
                    if stream is child.stdin:
                        try:
                            prompt = prompt[os.write(key.fd, prompt[:4096]):]
                            if prompt:
                                continue
                        except BrokenPipeError:
                            events.error = "Codex closed stdin early"
                    else:
                        chunk = os.read(key.fd, 65536)
                        if chunk:
                            total += len(chunk)
                            if total > MAX_STREAM:
                                events.limit_exceeded = True
                                events.error = "Codex output limit exceeded"
                                child.kill()
                                return child.wait()
                            if stream is child.stdout and not events.error:
                                events.feed(chunk)
                            elif stream is child.stderr:
                                # Local diagnostics only. Never expose stderr via MCP.
                                events.stderr.extend(chunk)
                                del events.stderr[:-4096]
                            continue
                    selector.unregister(stream)
                    stream.close()
            return child.wait()
        except BaseException:
            child.kill()
            child.wait()
            raise
