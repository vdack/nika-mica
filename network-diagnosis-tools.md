# NIKA 网络诊断实验（Native、Tool 与 CLI）

本实验在同一批 NIKA 网络诊断任务上比较三种方式：模型自己写命令、调用结构化工具、阅读命令说明后写命令。三组沿用 NIKA 对推理结果、推理延迟和推理轮数的定义。

## 在同一任务上运行三组

在 `108-67` 的 `~/nika-mica` 中，三组均沿用服务器 NIKA 的运行方式。`byo.langgraph` 在宿主 Python 进程执行，通过本机 MCP 网关访问实验节点，因此应使用可信的 agent 代码。服务器上的 `config/native.yaml`、`config/tool.yaml` 和 `config/cli.yaml` 取自同一份运行配置，仅 `agent.diagnosis_mode` 不同。模型、推理预算、节点权限、提交设置及试验次数一致。[LangGraph 配置示例](config/byo.langgraph.example.yaml)

使用服务器已有的 60 个案例，三组各写入独立结果目录：

```bash
cd ~/nika-mica
for mode in native tool cli; do
  .venv/bin/uv run --no-sync nika benchmark run --config config/local-small-60.yaml \
    --run-config "config/$mode.yaml" --result_dir "results/netdiag/$mode" --yes || break
done
```

每组的 `run.json` 记录 `diagnosis_mode`，各次运行的结果位于同目录的 `trials/`。按任务 ID 和 trial 对齐后，读取 NIKA 的推理结果、延迟与轮数。续跑时须使用该结果目录原有的模式。省略 `agent.diagnosis_mode` 会走 NIKA 常规工具选择流程。上面的 `--config` 使用当前工作树中的诊断工具运行任务。[CLI 参考](docs/operations/cli-reference.md)

---

## 三组模型如何诊断同一任务

| 模式 | 模型收到的诊断参考 | 诊断阶段可调用的工具 |
| --- | --- | --- |
| Native | 任务、环境、允许访问的节点，以及选择节点和执行命令的最小约定 | 仅 `exec_shell` |
| Tool | 相同的基础信息，加上本次实验所选 MCP 工具的名称、描述和参数 schema | `exec_shell` 和所选 MCP 工具 |
| CLI | 相同的基础信息，加上与所选工具对应的节点命令用法或简短操作提示 | 仅 `exec_shell` |

三组均使用 NIKA 的 `exec_shell(host_name, command, timeout=10)`。`host_name` 选择执行节点，`command` 由该节点的 shell 执行。三组采用相同的节点访问策略，都可以自行组织 shell 命令。诊断结束后，三组走同一提交阶段，使用相同的根因格式和评分器。[节点 shell](src/nika/mcp/servers/common/host_server.py) · [提交接口](src/nika/mcp/servers/common/task_server.py)

例如，要查 `r1` 发往 `10.0.0.8` 的流量会走哪个接口，Tool 可以调用 `ip_route_get(host_name="r1", target="10.0.0.8")`。CLI 看到用法 `ip route get <target>` 后可以调用 `exec_shell(host_name="r1", command="ip route get 10.0.0.8")`。Native 也能发出完全相同的调用，命令由模型自行决定。

## 首批诊断工具

首版选择使用 Linux `ip` 和 `ping` 的网络环境，新增五个通用 host 工具。每项都在 `host_name` 指定的节点执行，保留命令输出和错误信息。表中尖括号表示模型需要填入的参数。

| 新增 Tool | CLI 组收到的命令用法 | 可观察的网络状态 |
| --- | --- | --- |
| `ping_target(host_name, target, count=4)` | `ping -c <count> <target>`，默认发送 4 个包 | 从该节点到目标的丢包和往返时延 |
| `show_interfaces(host_name)` | `ip -br addr` | 接口状态及配置的地址 |
| `show_routes(host_name)` | `ip route show` | IPv4 主路由表中的路由和默认网关 |
| `ip_route_get(host_name, target)` | `ip route get <target>`，目标为 IPv4 地址 | 内核为该目的地址选择的路由及出接口 |
| `show_neighbors(host_name)` | `ip neigh show` | 邻居缓存中的地址、链路层地址和解析状态 |

## 复合工具的 CLI 提示

若在获准访问的节点上，用少量原生命令就能获取工具描述中的观测结果，**保留 Tool，并给 CLI 一条操作提示**。提示只写执行位置、命令用法、关键默认值和输出字段。工具选择和提示文本在运行任务前确定，所有故障共用，避免提示暗示应该检查哪个节点或如何解释结果。

| 现有工具 | 首版实验中的处理 | 依据 |
| --- | --- | --- |
| `curl_web_test` | 纳入 Tool。CLI 提示在所选节点使用 `curl -w` 采集各阶段耗时，按 `times` 重复，默认 5 次。实际命令选项和输出字段取自 NIKA 的 `curl_web_test_command`。 | 两种方式都能针对同一 URL 取得每次请求的观测值。 |
| `run_pingmesh_snapshot` | 从本次 Tool 和 CLI 目录同时省略。三组均可逐对执行 `ping`。 | 开发基线的 PingMesh 还根据网络设计判断预期隔离并汇总异常。逐对 `ping` 只能重现部分测量。 |
| `packet_capture_start/stop/inspect` | 从本次两份目录同时省略。 | 这组操作共享服务端分配的 `capture_id`、抓包产物和分页视图。 |
| `iperf_test`、`active_tcp_probe` | 首版暂缓。 | 前者涉及两端进程的启动和清理，后者要求可复现的探测载荷，均超出首批命令的范围。 |

此选择仅作用于本次实验的诊断入口。NIKA 的场景和后端继续决定哪些能力可用。厂商命令、Kubernetes 和专用遥测工具留给使用这些能力的后续任务。[工具注册表](src/nika/mcp/registry.py) · [curl 命令](src/nika/service/shell.py) · [PingMesh](src/nika/mcp/servers/common/pingmesh_server.py)

工具清单取实验目录与任务授权工具的交集。模型绑定与网关授权使用同一份清单。CLI 仅收到交集内的命令说明。若任务未授权 `exec_shell`，三种模式均会报错。[实验目录](src/nika/mcp/diagnosis.py) · [网关访问策略](src/nika/mcp/gateway/access.py)
