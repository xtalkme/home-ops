# Agents

Agents that prepare the tasks of the project Home-Ops in OpenTodo. Each one is a Hermes with its own pod and keys, made from the same files in `agent`.

| Agent    | Does                                          | Model      | Column     |
| -------- | --------------------------------------------- | ---------- | ---------- |
| Refiner  | Asks what is unclear and makes the task sharp | Muse       | Refinement |
| Designer | Chooses the approach                          | Opus 5.6   | Design     |
| Reviewer | Judges the approach and its risks             | Sonnet 5.6 | Design     |

The dispatcher starts them: a small script, no AI, in `dispatcher/resources/dispatcher.py`. They are also in Hermes, each as a machine (Settings > Machines), to read along or talk to them.

## What happens to a task

1. **Refinement:** the Refiner first asks what only Stefan can decide; the task then goes to Approval. With nothing left to ask, it writes the assignment as a comment and the task goes to Design.
2. **Design:** the Designer writes the design and the Reviewer checks it. With objections, the Designer gets one more round.
3. **Approval:** Stefan gets a message on his phone (ntfy, topic `tasks`) and decides. An answer goes in a comment; then move the task back to Refinement or Design.

Build and Review are not automated: Stefan builds together with Claude Code.

Each agent has one job and a point where it must hand over: the Refiner at a question, the Designer at details that only show when building, the Reviewer after about 15 lookups.

The Refiner runs on Muse, on the GPU in the house, and costs no Claude tokens. It waits for other work on that GPU, and pushes Qwen4 (speech) off the card.

- **Every minute** the dispatcher looks at both columns. It starts an agent at the second look, so there is time to undo a wrong drag.
- **Stop one task:** move it to another column. The agent stops within a minute.
- **Stop everything:** make a task called `STOP` in Home-Ops. Running agents stop and nothing starts until it is ticked off. The running tasks then start again from the first step of their column.
- **Limits:** one task at a time per agent, 30 minutes per run, two tries if an agent breaks off. After that the task goes to Approval with the reason.
- **"Done" has to show:** without a new comment on the task, it counts as failed.

## Rights

| They can                                                 | They can't                                                      |
| -------------------------------------------------------- | --------------------------------------------------------------- |
| Read tasks of Home-Ops and add a comment                 | Create, change, move or complete a task                         |
| Read Flux, Kubernetes and metrics                        | Read logs or Secrets, or change the cluster                     |
| Read a copy of this repository, refreshed each 5 minutes | Change files, run commands, push or open a pull request         |
| Search and read the web, through SearXNG and Firecrawl   | Reach the home network or any address not in the network policy |

- **The agentgateway decides** which models and tools each key gets (`ai/agentgateway`). The settings here only keep out what an agent doesn't need.
- **Hermes holds the key of each page,** put there by `machines.py` in `ai/hermes`. So Hermes could act as one of these agents; that is fine while they can only read and comment. Do not link an agent with more rights this way.
- **The dispatcher** can read and comment, and move tasks to Design, Approval and Review. It can't start a build: only Stefan moves a task to Build.
- **Starting a run** (port 8642) needs the key of that agent from `shared/secret.sops.yaml`, and the network policy lets only the dispatcher reach it.

## Maintenance

- **Instructions:** `shared/resources/<agent>.md`. What holds for all work in this repository is in `AGENTS.md`, which they read first.
- **Nothing is kept:** chats and changes on the page are gone after a restart. Results are in OpenTodo.
- **Stop one agent:** suspend its HelmRelease and scale its Deployment to 0.
- **Another agent:** add a Kustomization to `ks.yaml`, instructions, two keys in `shared/secret.sops.yaml`, and its keys and tools in the agentgateway. Also add its name to the network policies of the agentgateway, SearXNG, Firecrawl and Hermes, and to `machines.py`.
