# Agents

Agents that prepare the tasks of the project Home-Ops in OpenTodo. Each one is a Hermes with its own pod and keys, made from the same files in `agent`.

| Agent    | Does                                               | Model      | Column     |
| -------- | -------------------------------------------------- | ---------- | ---------- |
| Planner  | Writes down what should happen, and when it's done | Sonnet 5.6 | Refinement |
| Designer | Works out how                                      | Opus 5.6   | Design     |
| Reviewer | Checks the design                                  | Sonnet 5.6 | Design     |

Nothing starts them yet: that will be the job of the dispatcher, a small program that looks at the columns. Until then, you can talk to them in Hermes: each is a machine there (Settings > Machines).

## Rights

| They can                                                 | They can't                                                      |
| -------------------------------------------------------- | --------------------------------------------------------------- |
| Read tasks of Home-Ops and add a comment                 | Create, change, move or complete a task                         |
| Read Flux, Kubernetes and metrics                        | Read logs or Secrets, or change the cluster                     |
| Read a copy of this repository, refreshed each 5 minutes | Change files, run commands, push or open a pull request         |
| Search and read the web, through SearXNG and Firecrawl   | Reach the home network or any address not in the network policy |

- **The agentgateway decides** which models and tools each key gets (`ai/agentgateway`). The settings here only keep out what an agent doesn't need.
- **Hermes holds the key of each page,** put there by `machines.py` in `ai/hermes`. So Hermes could act as one of these agents; that is fine while they can only read and comment. Do not link an agent with more rights this way.
- **Starting a run** (port 8642) needs the key of that agent from `shared/secret.sops.yaml`, and the network policy lets only the dispatcher reach it.

## Maintenance

- **Instructions:** `shared/resources/<agent>.md`. What holds for all work in this repository is in `AGENTS.md`, which they read first.
- **Nothing is kept:** chats and changes on the page are gone after a restart. Results are in OpenTodo.
- **Stop one agent:** suspend its HelmRelease and scale its Deployment to 0.
- **Another agent:** add a Kustomization to `ks.yaml`, instructions, two keys in `shared/secret.sops.yaml`, and its keys and tools in the agentgateway. Also add its name to the network policies of the agentgateway, SearXNG, Firecrawl and Hermes, and to `machines.py`.
