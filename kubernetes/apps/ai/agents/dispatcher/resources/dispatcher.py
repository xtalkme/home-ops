"""Starts the agents for tasks in OpenTodo, and moves the tasks along.

Once a minute it looks at the columns Refinement and Design. It is plain code, not AI:
an agent cannot change the limits below. See ../../README.md for the whole flow.
"""

import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

INTERVAL = float(os.environ.get("INTERVAL", "60"))
# A run that takes longer is stopped
RUN_LIMIT = float(os.environ.get("RUN_LIMIT", "1800"))
# A task has to be in its column for this many checks, so a wrong drag can be undone
CHECKS = 2
# Designs per stay in the column Design
ROUNDS = 2
# Starts per step, for when an agent restarts halfway
TRIES = 2
# Failed checks in a row before a message goes out
ALARM_AFTER = 15

PROJECT = os.environ["PROJECT_ID"]
REFINEMENT = os.environ["SECTION_REFINEMENT"]
DESIGN = os.environ["SECTION_DESIGN"]
APPROVAL = os.environ["SECTION_APPROVAL"]
FIRST_STEP = {REFINEMENT: "refiner", DESIGN: "designer"}
AGENTS = ("refiner", "designer", "reviewer")
AGENT_URL = os.environ["AGENT_URL"]
RUN_KEYS = {a: os.environ[f"{a.upper()}_RUN_KEY"] for a in AGENTS}

STATE = pathlib.Path(os.environ.get("STATE_FILE", "/data/state.json"))
ALIVE = pathlib.Path(os.environ.get("ALIVE_FILE", "/tmp/alive"))

BROKE_OFF = ("failed", "interrupted")
STOPPED = ("cancelled", "stopped")
RESULT = re.compile(r"RESULT:\W*(done|question|failed|approved|changes)\b")
ALLOWED = {
    "refiner": ("done", "question", "failed"),
    "designer": ("done", "question", "failed"),
    "reviewer": ("approved", "changes", "failed"),
}


def log(*words):
    print(time.strftime("%H:%M:%S"), *words, flush=True)


def http(method, url, body=None, headers=None):
    data = None if body is None else json.dumps(body).encode()
    request = urllib.request.Request(
        url, data, {"Content-Type": "application/json", **(headers or {})}, method=method
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read().decode(), response.headers


class OpenTodo:
    """OpenTodo's MCP server, through the agentgateway."""

    def __init__(self):
        self.headers = {
            "Authorization": "Bearer " + os.environ["AGENTGATEWAY_API_KEY"],
            "Accept": "application/json, text/event-stream",
        }
        self.number = 0
        hello = {
            "protocolVersion": "2025-06-18",
            "capabilities": {},
            "clientInfo": {"name": "dispatcher", "version": "1"},
        }
        self.request("initialize", hello)
        self.request("notifications/initialized", {}, notification=True)

    def request(self, method, params, notification=False):
        body = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notification:
            self.number += 1
            body["id"] = self.number
        text, headers = http("POST", os.environ["OPENTODO_MCP_URL"], body, self.headers)
        if headers.get("Mcp-Session-Id"):
            self.headers["Mcp-Session-Id"] = headers["Mcp-Session-Id"]
        if notification:
            return None
        events = [line[5:] for line in text.splitlines() if line.startswith("data:")]
        for event in events or [text]:
            answer = json.loads(event)
            if answer.get("id") == self.number:
                if "error" in answer:
                    raise RuntimeError(f"{method}: {answer['error']}")
                return answer["result"]
        raise RuntimeError(f"{method}: no answer")

    def call(self, tool, **arguments):
        result = self.request("tools/call", {"name": tool, "arguments": arguments})
        text = result["content"][0]["text"]
        if result.get("isError"):
            raise RuntimeError(f"{tool}: {text[:200]}")
        return json.loads(text)

    def tasks(self):
        found, cursor = [], None
        while True:
            page = self.call("list_tasks", project_id=PROJECT, **({"cursor": cursor} if cursor else {}))
            found += page["tasks"]
            cursor = page.get("next_cursor")
            if not cursor:
                return [t for t in found if not t.get("parent_id")]

    def comments(self, task):
        """The ids of the comments that others wrote."""
        answer = self.call("get_task", id=task)
        comments = answer.get("comments") or answer.get("task", {}).get("comments") or []
        return [c["id"] for c in comments if not c["author_is_you"]]


class Agent:
    """The API server of one agent."""

    def __init__(self, name):
        self.url = AGENT_URL.replace("AGENT", name) + "/v1/runs"
        self.headers = {"Authorization": "Bearer " + RUN_KEYS[name]}

    def start(self, text, key):
        # The same key gives the same run back, so a start is never done twice
        body = {"input": text, "session_id": key}
        answer, _ = http("POST", self.url, body, {**self.headers, "Idempotency-Key": key})
        return json.loads(answer)["run_id"]

    def status(self, run):
        """The run, or None when the agent no longer knows it (it was restarted)."""
        try:
            return json.loads(http("GET", f"{self.url}/{run}", None, self.headers)[0])
        except urllib.error.HTTPError as error:
            if error.code == 404:
                return None
            raise

    def stop(self, run):
        try:
            http("POST", f"{self.url}/{run}/stop", {}, self.headers)
        except (OSError, ValueError) as error:
            log("could not stop", run, error)


class Dispatcher:
    def __init__(self):
        self.state = {"tasks": {}, "messages": [], "stopped": False}
        if STATE.exists():
            self.state.update(json.loads(STATE.read_text()))
            # An agent that was renamed or removed: its tasks start again
            tasks = self.state["tasks"]
            self.state["tasks"] = {t: e for t, e in tasks.items() if e["step"] in AGENTS}
        self.failures = 0

    def save(self):
        new = STATE.with_suffix(".new")
        new.write_text(json.dumps(self.state))
        new.replace(STATE)

    # Messages to the phone

    def message(self, title, text, task=None):
        self.state["messages"].append({"title": title, "message": text, "task": task})

    def send_messages(self):
        while self.state["messages"]:
            m = self.state["messages"][0]
            body = {"topic": "tasks", "title": m["title"], "message": m["message"]}
            if m["task"]:
                body["click"] = f"{os.environ['TODO_URL']}/task/{m['task']}"
            try:
                http("POST", os.environ["NTFY_URL"], body, {"Authorization": "Bearer " + os.environ["NTFY_TOKEN"]})
            except OSError as error:
                log("ntfy:", error)
                return
            self.state["messages"].pop(0)

    # One check

    def check(self):
        todo = OpenTodo()
        tasks = todo.tasks()
        entries = self.state["tasks"]

        stop = any(t["untrusted_text"]["title"].strip().casefold() == "stop" for t in tasks)
        if stop != self.state["stopped"]:
            self.state["stopped"] = stop
            log("stopped" if stop else "resumed")
            self.message(
                "Agents gestopt" if stop else "Agents gaan verder",
                "Vink de taak STOP af om verder te gaan." if stop else "De taak STOP is weg.",
            )
        here = {} if stop else {t["id"]: t for t in tasks if t.get("section_id") in FIRST_STEP}

        for task, entry in list(entries.items()):
            if task not in here or here[task]["section_id"] != entry["column"]:
                if entry["run"]:
                    log(task, "left its column, stopping", entry["step"])
                    Agent(entry["step"]).stop(entry["run"])
                del entries[task]

        for task, details in here.items():
            title = details["untrusted_text"]["title"]
            if task not in entries:
                column = details["section_id"]
                entries[task] = {
                    "column": column, "since": int(time.time()), "checks": 0, "step": FIRST_STEP[column],
                    "round": 1, "try": 1, "run": None, "started": 0, "before": [], "finish": None,
                }
            entry = entries[task]
            entry["checks"] += 1
            if entry["checks"] < CHECKS:
                continue
            try:
                self.advance(todo, task, title, entry)
            except (OSError, RuntimeError, ValueError, KeyError) as error:
                # One task or agent with a problem does not hold up the others
                log(task, entry["step"], "error:", error)
            self.save()

    def advance(self, todo, task, title, entry):
        if entry["finish"]:
            self.finish(todo, task, title, entry)
        elif entry["started"]:
            self.follow(todo, task, title, entry)
        elif not any(e["started"] and e["step"] == entry["step"] and not e["finish"] for e in self.state["tasks"].values()):
            # One task at a time per agent
            entry["before"] = todo.comments(task)
            entry["started"] = time.time()
            self.save()
            self.start(task, title, entry)

    def start(self, task, title, entry):
        step, turn = entry["step"], entry["round"]
        text = f'Task "{title[:100]}", id {task}. '
        if step == "refiner":
            text += "Ask what only Stefan can decide, or write the assignment if nothing is left to ask."
        elif step == "designer" and turn == 1:
            text += "Write the design."
        elif step == "designer":
            text += "The reviewer asked for changes: see the latest comments. Write the new design."
        else:
            text += f"Check the latest design. This is round {turn} of {ROUNDS}."
        key = f"{task}-{entry['since']}-{step}-{turn}-{entry['try']}"
        entry["run"] = Agent(step).start(text, key)
        log(task, "started", step, "round", turn, "try", entry["try"])

    def follow(self, todo, task, title, entry):
        step = entry["step"]
        late = time.time() - entry["started"] > RUN_LIMIT
        try:
            if not entry["run"]:
                # The start failed halfway; the key makes this safe to repeat
                self.start(task, title, entry)
            run = Agent(step).status(entry["run"])
        except (OSError, ValueError):
            if late:
                self.end(todo, task, title, entry, "failed", "was niet bereikbaar")
                return
            raise

        status = run["status"] if run else "failed"
        if status in STOPPED:
            # Somebody did that in Hermes
            self.end(todo, task, title, entry, "failed", "werd gestopt")
        elif status in BROKE_OFF:
            log(task, step, "ended with", status if run else "a restart")
            if entry["try"] < TRIES:
                entry.update({"try": entry["try"] + 1, "run": None, "started": 0})
            else:
                self.end(todo, task, title, entry, "failed", "stopte twee keer voortijdig")
        elif status == "completed":
            found = RESULT.findall(run.get("output") or "")
            result = found[-1] if found else None
            if result not in ALLOWED[step]:
                self.end(todo, task, title, entry, "failed", "gaf geen duidelijk resultaat")
            elif result != "failed" and not set(todo.comments(task)) - set(entry["before"]):
                # Do not believe "done" without something to read
                self.end(todo, task, title, entry, "failed", "zei klaar te zijn, maar plaatste geen reactie")
            else:
                self.end(todo, task, title, entry, result, "kwam er niet uit")
        elif late:
            Agent(step).stop(entry["run"])
            self.end(todo, task, title, entry, "failed", f"was na {RUN_LIMIT / 60:.0f} minuten niet klaar")

    def end(self, todo, task, title, entry, result, reason):
        """Decides what comes after a step."""
        step = entry["step"]
        log(task, step, result, reason if result == "failed" else "")
        if step == "designer" and result == "done":
            entry.update({"step": "reviewer", "try": 1, "run": None, "started": 0})
            return
        if step == "reviewer" and result == "changes" and entry["round"] < ROUNDS:
            entry.update({"step": "designer", "round": entry["round"] + 1, "try": 1, "run": None, "started": 0})
            return

        name, comment = step.capitalize(), None
        if result == "failed":
            news = f"{name} {reason}"
            comment = f"{news}. Zet de taak terug om het opnieuw te proberen."
        elif result == "question":
            news = f"{name} heeft een vraag"
        elif result == "changes":
            news = f"Na {ROUNDS} rondes heeft de Reviewer nog bezwaren"
            comment = f"{news}. Lees de laatste reacties en beslis zelf."
        else:
            news = "Plan en ontwerp liggen klaar"
        to = DESIGN if step == "refiner" and result == "done" else APPROVAL
        entry["finish"] = {"to": to, "comment": comment, "news": news if to == APPROVAL else None}
        self.finish(todo, task, title, entry)

    def finish(self, todo, task, title, entry):
        """Comments and moves the task. Runs again at the next check if OpenTodo fails."""
        finish = entry["finish"]
        if finish["comment"]:
            todo.call("add_comment", task_id=task, body=finish["comment"])
            finish["comment"] = None
        todo.call("move_tasks", ids=[task], project_id=PROJECT, section_id=finish["to"])
        log(task, "moved to", "Design" if finish["to"] == DESIGN else "Approval")
        if finish["news"]:
            self.message(title[:100], finish["news"], task)
        del self.state["tasks"][task]

    def run(self):
        while True:
            begin = time.monotonic()
            try:
                self.check()
                if self.failures >= ALARM_AFTER:
                    self.message("Dispatcher werkt weer", "OpenTodo is weer bereikbaar.")
                self.failures = 0
            except (OSError, RuntimeError, ValueError, KeyError) as error:
                self.failures += 1
                log("check failed:", error)
                if self.failures == ALARM_AFTER:
                    self.message("Dispatcher kan OpenTodo niet lezen", "Er start niets tot dat weer lukt.")
            self.send_messages()
            self.save()
            ALIVE.touch()
            time.sleep(max(0, INTERVAL - (time.monotonic() - begin)))


if __name__ == "__main__":
    log("started, python", sys.version.split()[0])
    Dispatcher().run()
