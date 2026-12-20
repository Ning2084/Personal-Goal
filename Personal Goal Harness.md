# GoalOS  
## Personal Research and Project Execution Agent

> 一个面向长期个人目标的 Agent Harness。用户输入目标、时间、背景和约束，Agent 自主规划任务、调用工具、运行 Sandbox、协作多个 Agent、保存长期记忆、处理异常并验证最终交付物，直到目标满足验收条件。

---

# 1. 项目定位

## 1.1 产品名称

**GoalOS**

英文副标题：

> A Durable Personal Agent for Long-Horizon Goal Execution

中文定位：

> 面向长期目标的个人执行型 Agent。

## 1.2 产品解决的问题

普通 AI 助手通常围绕一次提问生成一次回答。

GoalOS 面向以下类型的长期目标：

- 学习一项技术
- 完成一个研究课题
- 完成一个软件项目
- 准备求职和面试
- 阅读并复现论文
- 完成实验并生成报告
- 准备考试
- 制定长期计划并持续执行

用户不需要提前规定全部操作步骤，只需要说明：

- 想完成什么
- 为什么完成
- 什么时候完成
- 当前基础如何
- 有哪些资料
- 有哪些限制
- 哪些操作需要人工确认

GoalOS 负责持续推进目标，并在最终阶段给出可验证的完成结果。

---

# 2. 产品核心概念

## 2.1 Goal

Goal 是用户希望最终完成的长期目标。

示例：

> 在 8 周内掌握 Agent Harness，并完成一个可以用于面试展示的 Personal Agent 项目。

一个 Goal 必须包含：

- 目标描述
- 目标背景
- 截止时间
- 当前状态
- 用户约束
- 资源限制
- 验收条件
- 期望交付物
- 风险等级
- 用户授权范围
- 当前进度
- 已完成证据
- 未完成事项

## 2.2 Task

Task 是 Goal 下的可执行任务。

示例：

- 阅读 OpenAI Sandbox 文档
- 实现工具注册中心
- 创建 PostgreSQL 任务表
- 编写 Agent Loop
- 运行任务恢复测试
- 生成面试演示文档

## 2.3 Run

Run 是一次具体的 Agent 执行过程。

同一个 Task 可以有多个 Run：

- 第一次执行失败
- 第二次执行重试
- 人工审批后恢复
- 修改计划后再次执行

## 2.4 Step

Step 是一次 Agent Loop 内的行动。

一个 Step 可能是：

- 读取 Workspace 文件
- 请求模型决策
- 调用搜索工具
- 启动 Sandbox
- 委派给 Research Agent
- 写入记忆
- 触发人工审批
- 执行结果验证

## 2.5 Workspace

每个 Goal 都拥有独立 Workspace。

Workspace 用于保存：

- 用户资料
- 研究材料
- Agent 生成的文件
- 代码
- 实验结果
- 任务日志
- 记忆文件
- 证据
- 最终交付物

## 2.6 Evidence

Evidence 是支撑任务结果和最终结论的证据。

证据可以来自：

- 网页
- 论文
- 本地文件
- 实验日志
- Sandbox 输出
- 测试结果
- 用户确认
- 工具调用结果

## 2.7 Artifact

Artifact 是 Agent 生成或修改的最终产物。

例如：

- Markdown 文档
- PDF
- CSV
- JSON
- PPT
- 代码仓库
- 实验图表
- 项目演示页面

---

# 3. 产品示例

## 3.1 用户创建目标

用户输入：

> 我希望在 8 周内掌握 Agent Harness，并完成一个可以用于面试展示的 Personal Agent 项目。我每周可以投入 15 小时，熟悉 Python 和基础 LLM 调用，但不熟悉 Sandbox、任务持久化和多 Agent 系统。最终需要有代码、架构文档、演示视频和面试介绍。

## 3.2 GoalOS 自动提取目标信息

```json
{
  "title": "掌握 Agent Harness 并完成 Personal Agent 项目",
  "deadline": "2027-02-15",
  "weekly_hours": 15,
  "current_level": {
    "python": "intermediate",
    "llm_api": "basic",
    "agent_runtime": "beginner",
    "sandbox": "beginner",
    "durable_execution": "beginner"
  },
  "deliverables": [
    "可运行的 Agent Harness",
    "技术架构文档",
    "功能演示",
    "实验记录",
    "面试介绍文档"
  ],
  "constraints": [
    "每周投入时间不超过 15 小时",
    "使用 Python",
    "需要包含 Sandbox、HITL、Multi-Agent、Memory 和 Langfuse"
  ],
  "acceptance_criteria": [
    "可以创建一个长期 Goal",
    "Agent 能够自主拆解任务",
    "任务状态可以持久化",
    "Agent 可以暂停和恢复",
    "工具调用支持权限策略",
    "高风险工具调用需要人工审批",
    "最终结果可以通过 Verifier 验证"
  ]
}
```

## 3.3 Agent 的持续执行过程

```text
分析用户背景
→ 制定学习和项目计划
→ 读取官方文档
→ 建立技术知识库
→ 创建代码 Workspace
→ 实现 Agent Loop
→ 运行 Sandbox 实验
→ 发现错误
→ 分析失败原因
→ 修改任务计划
→ 继续执行
→ 请求用户审批
→ 完成剩余模块
→ 运行验收测试
→ 生成最终项目和面试材料
```

---

# 4. 产品形态

## 4.1 推荐形态

# Web 控制台 + 本地执行器

## 4.2 Web 控制台

Web 负责：

- 创建 Goal
- 查看 Goal 状态
- 查看任务和里程碑
- 查看 Agent 执行过程
- 审批高风险操作
- 浏览 Workspace
- 查看记忆
- 查看证据
- 查看运行日志
- 查看 Langfuse 观测数据
- 下载最终产物

## 4.3 本地执行器

本地执行器负责：

- 访问用户授权的本地文件夹
- 连接本地浏览器
- 运行本地 Sandbox
- 执行代码和实验
- 访问本地项目
- 接收后台任务
- 将本地结果同步到 GoalOS

## 4.4 形态选择原因

纯 Web 可以快速展示产品，但本地文件、实验环境和桌面应用访问能力有限。

纯桌面软件能够访问本地环境，但部署、更新和跨平台维护成本更高。

混合形态可以同时展示：

- Web 产品体验
- Agent Runtime
- Sandbox
- Workspace
- 本地权限控制
- 后台任务
- 远程审批
- 跨设备继续执行

---

# 5. 系统总体架构

```mermaid
flowchart TB
    U["用户"]
    WEB["Web 控制台"]
    API["API Gateway"]
    ORCH["Goal Orchestrator"]
    LOOP["Agent Runtime Loop"]
    POLICY["Tool Governance Policy Engine"]
    MEMORY["Memory Service"]
    TASK["Task Service"]
    WORKSPACE["Workspace Service"]
    OBS["Langfuse + OpenTelemetry"]
    DB[("PostgreSQL")]
    REDIS[("Redis")]
    SANDBOX["Sandbox Manager"]
    TOOLS["MCP Tool Gateway"]
    EXEC["Local Executor"]
    ARTIFACT["Artifact Service"]

    U --> WEB
    WEB --> API
    API --> ORCH
    ORCH --> LOOP
    LOOP --> POLICY
    LOOP --> MEMORY
    LOOP --> TASK
    LOOP --> WORKSPACE
    LOOP --> SANDBOX
    LOOP --> TOOLS
    LOOP --> ARTIFACT
    ORCH --> DB
    TASK --> DB
    MEMORY --> DB
    WORKSPACE --> DB
    API --> REDIS
    TASK --> REDIS
    SANDBOX --> EXEC
    LOOP --> OBS
    TOOLS --> OBS
    SANDBOX --> OBS
```

---

# 6. 控制平面和执行平面

## 6.1 控制平面

控制平面负责：

- Goal 管理
- Agent Loop
- 模型调用
- 工具路由
- 权限策略
- HITL 审批
- 任务持久化
- 任务恢复
- 记忆读写
- 运行审计
- Langfuse 观测
- 事件通知

控制平面应该运行在可信服务环境中。

## 6.2 执行平面

执行平面负责：

- Shell
- Python
- 文件处理
- 浏览器操作
- 代码执行
- 实验执行
- 依赖安装
- 本地服务
- 生成文件
- 运行测试

执行平面运行在隔离 Sandbox 或本地执行器中。

OpenAI 的 Sandbox Agent 架构也将 Harness 作为控制平面，把 Sandbox 作为独立执行环境，用于文件、命令、依赖、端口和可恢复状态管理。[developers.openai.com](https://developers.openai.com/api/docs/guides/agents-api/architecture?utm_source=chatgpt.com)

---

# 7. 全量功能模块

## 7.1 用户和身份模块

功能包括：

- 用户注册
- 用户登录
- OAuth 登录
- 用户资料
- 用户偏好
- 时区设置
- 通知设置
- 模型设置
- 数据保留设置
- API Key 管理
- 设备管理
- 登录记录

核心数据：

```text
User
UserPreference
UserCredential
UserSession
UserDevice
```

---

## 7.2 Goal 管理模块

功能包括：

- 创建 Goal
- 编辑 Goal
- 暂停 Goal
- 恢复 Goal
- 取消 Goal
- 修改截止时间
- 修改约束
- 修改验收标准
- 查看 Goal 历史版本
- 查看当前计划
- 查看 Goal 运行记录
- 查看 Goal 完成率
- 查看阻塞原因

Goal 状态：

```text
DRAFT
ACTIVE
PAUSED
WAITING_USER
WAITING_APPROVAL
BLOCKED
VERIFYING
COMPLETED
FAILED
CANCELLED
EXPIRED
```

---

## 7.3 目标解析模块

用户可以输入自然语言目标。

Goal Parser 负责提取：

- 目标名称
- 目标结果
- 起止时间
- 当前基础
- 用户资源
- 限制条件
- 交付物
- 验收条件
- 隐含依赖
- 需要澄清的问题

如果目标缺少关键内容，Agent 必须进入 `WAITING_USER`，不能自行猜测。

---

## 7.4 计划生成模块

Planner Agent 负责生成：

- 里程碑
- 任务
- 任务依赖
- 预计耗时
- 任务优先级
- 所需工具
- 所需 Agent
- 任务验收条件
- 任务风险
- 任务预算

计划不是固定流程。

Agent 可以根据以下情况修改计划：

- 任务失败
- 资料不完整
- 用户新增要求
- 目标延期
- 工具不可用
- 实验结果不符合预期
- 当前路径收益过低
- 发现新的依赖

---

## 7.5 任务管理模块

功能包括：

- 创建任务
- 修改任务
- 删除任务
- 任务排序
- 任务依赖
- 任务分组
- 任务重试
- 任务取消
- 任务暂停
- 任务恢复
- 任务超时
- 任务租约
- 任务抢占
- 任务状态流转
- 任务事件记录

任务状态：

```text
PENDING
READY
RUNNING
WAITING_APPROVAL
WAITING_USER
RETRYING
BLOCKED
SUCCEEDED
FAILED
CANCELLED
SKIPPED
```

---

## 7.6 Agent Loop 模块

Agent Loop 负责：

- 读取当前 Goal 状态
- 读取当前 Task 状态
- 组装上下文
- 请求模型决策
- 解析模型行动
- 检查工具权限
- 执行工具
- 保存结果
- 触发验证
- 写入事件
- 写入记忆
- 判断是否继续
- 判断是否暂停
- 判断是否完成

---

## 7.7 Multi-Agent 模块

支持：

- Supervisor Agent
- Agent-as-Tool
- Agent Handoff
- 并行子 Agent
- 子 Agent 超时
- 子 Agent 重试
- 子 Agent 结果合并
- 子 Agent 任务取消
- 子 Agent 权限继承
- 子 Agent 独立 Workspace
- 子 Agent Trace 关联

---

## 7.8 Research 模块

Research Agent 可以：

- 搜索网页
- 搜索论文
- 读取 PDF
- 读取 Markdown
- 提取关键事实
- 提取引用
- 识别相互矛盾的信息
- 记录来源
- 建立证据关系
- 生成研究摘要
- 提出后续研究问题

Research Agent 不应直接修改最终 Goal 状态，只能提交研究结果和建议。

---

## 7.9 Sandbox 模块

功能包括：

- 创建 Sandbox
- 销毁 Sandbox
- 恢复 Sandbox
- 保存 Sandbox 快照
- 执行 Shell
- 执行 Python
- 安装依赖
- 运行测试
- 运行实验
- 读取标准输出
- 读取标准错误
- 获取退出码
- 获取资源使用量
- 控制网络出口
- 控制文件挂载
- 限制 CPU
- 限制内存
- 限制执行时间
- 终止失控进程

---

## 7.10 Workspace 模块

功能包括：

- 创建 Workspace
- 文件上传
- 文件下载
- 文件预览
- 文件搜索
- 文件版本
- 文件 diff
- 文件移动
- 文件删除
- 目录权限
- Artifact 注册
- 文件哈希
- 文件来源追踪
- Workspace 快照
- Workspace 恢复

---

## 7.11 Tool Gateway 模块

功能包括：

- 工具注册
- 工具发现
- 工具版本管理
- 工具 Schema 管理
- 工具权限校验
- 工具参数校验
- 工具调用限流
- 工具调用重试
- 工具调用超时
- 工具调用幂等
- 工具调用审计
- 工具风险判断
- 工具审批触发
- 工具结果规范化

MCP 可以作为外部工具接入协议，但 Tool Gateway 仍然需要维护自己的权限和风险策略。MCP 规范定义了工具、资源、提示和授权机制，当前任务扩展还支持异步任务句柄。[github.com](https://github.com/modelcontextprotocol/modelcontextprotocol/blob/main/docs/specification/2026-07-28/server/tools.mdx?utm_source=chatgpt.com)

---

## 7.12 HITL 模块

功能包括：

- 生成审批请求
- 展示工具参数
- 展示风险说明
- 展示相关证据
- 批准
- 拒绝
- 修改参数后批准
- 设置审批有效期
- 审批超时
- 审批撤销
- 审批历史
- 审批责任人
- 审批结果追踪
- 审批后恢复任务

---

## 7.13 Memory 模块

功能包括：

- 读取工作记忆
- 读取事件记忆
- 读取语义记忆
- 读取程序记忆
- 写入记忆候选
- 记忆冲突检测
- 记忆合并
- 记忆删除
- 记忆过期
- 记忆重要性评分
- 记忆来源追踪
- 记忆版本
- 用户手动修改记忆
- 后台整理记忆

---

## 7.14 Scheduler 模块

功能包括：

- 定时唤醒 Goal
- 定时检查任务
- 定时生成进度报告
- 定时整理记忆
- 定时扫描阻塞任务
- 事件触发
- Webhook 触发
- 截止日期提醒
- 任务超时提醒

---

## 7.15 Artifact 模块

功能包括：

- 注册产物
- 产物版本
- 产物预览
- 产物下载
- 产物来源
- 产物验证
- 产物状态
- 产物依赖
- 产物发布
- 产物回滚

---

## 7.16 Evidence 模块

功能包括：

- 保存来源
- 保存来源 URL
- 保存来源快照
- 保存引用片段
- 保存实验日志
- 保存工具结果
- 保存用户确认
- 关联 Task
- 关联 Goal
- 关联 Artifact
- 计算证据覆盖率

---

## 7.17 观测模块

功能包括：

- Agent Trace
- Agent Graph
- Task Session
- Tool Span
- Sandbox Span
- HITL Span
- Token 统计
- 成本统计
- 延迟统计
- 错误统计
- 重试统计
- 失败原因
- 人工评分
- 自动评估
- 运行回放

Langfuse 支持将多个 Trace 组织成 Session，也可以展示 Agent Graph 和人工、自动评分。[langfuse.com](https://langfuse.com/docs/observability/features/agent-graphs?utm_source=chatgpt.com)

---

# 8. Agent 角色设计

## 8.1 Goal Manager Agent

### 职责

- 理解最终目标
- 管理 Goal 状态
- 读取进度
- 选择下一步行动
- 判断是否需要重新规划
- 判断是否需要用户输入
- 判断是否完成

### 可以使用的工具

- `get_goal`
- `get_tasks`
- `get_workspace_summary`
- `get_memory`
- `create_task`
- `update_task`
- `request_user_input`
- `delegate_agent`
- `run_verifier`
- `pause_goal`
- `complete_goal`

### 限制

- 不直接执行高风险外部操作
- 不绕过 Tool Gateway
- 不直接修改审计日志
- 不可以自行将任务标记为完成
- 必须经过 Verifier

---

## 8.2 Planner Agent

### 职责

- 拆分目标
- 建立任务依赖
- 估算任务成本
- 生成计划
- 修改计划
- 合并重复任务
- 识别阻塞依赖

### 输出

```json
{
  "plan_version": 4,
  "milestones": [
    {
      "title": "完成 Agent Runtime",
      "tasks": [
        {
          "title": "实现 ReAct Loop",
          "priority": "high",
          "dependencies": [],
          "required_capabilities": [
            "model.call",
            "workspace.write",
            "sandbox.exec"
          ],
          "acceptance_criteria": [
            "支持连续工具调用",
            "支持工具错误反馈",
            "支持状态持久化"
          ]
        }
      ]
    }
  ],
  "changes": [
    "将 Sandbox 网络限制测试提前",
    "新增任务恢复测试"
  ]
}
```

---

## 8.3 Research Agent

### 职责

- 查询资料
- 读取论文
- 比较不同方案
- 提取证据
- 识别冲突
- 形成研究结论

### 输出

```json
{
  "research_question": "如何实现可恢复的 Agent Task",
  "findings": [
    {
      "claim": "任务执行需要保存步骤状态和工具结果",
      "confidence": 0.91,
      "evidence_ids": [
        "evidence_001",
        "evidence_002"
      ]
    }
  ],
  "open_questions": [
    "是否使用 Temporal 作为任务编排引擎"
  ],
  "recommendation": "使用 PostgreSQL 保存任务事实状态，Redis 保存队列和租约"
}
```

---

## 8.4 Execution Agent

### 职责

- 读取代码和文件
- 编写代码
- 调用 Sandbox
- 运行测试
- 处理执行错误
- 生成文件
- 返回执行结果

### 工具

- `workspace.read`
- `workspace.write`
- `workspace.patch`
- `sandbox.exec`
- `sandbox.install`
- `sandbox.test`
- `artifact.create`

### 限制

- 只能访问授权 Workspace
- 不能读取宿主机任意目录
- 不能访问未授权网络
- 安装依赖需要策略判断
- 外部写操作需要 HITL

---

## 8.5 Review Agent

### 职责

- 审查代码
- 审查文档
- 审查任务结果
- 检查是否满足要求
- 检查是否存在遗漏
- 提出修改建议

### 输出

```json
{
  "status": "needs_revision",
  "issues": [
    {
      "severity": "high",
      "description": "任务恢复逻辑没有覆盖 Worker 崩溃场景",
      "related_task_id": "task_123"
    }
  ],
  "required_actions": [
    "增加 Worker 重启测试",
    "记录恢复前后的 checkpoint"
  ]
}
```

---

## 8.6 Memory Agent

### 职责

- 发现长期有效信息
- 提炼用户偏好
- 整理成功执行路径
- 合并重复记忆
- 处理记忆冲突
- 降低上下文体积

### 记忆写入原则

- 临时信息不进入长期记忆
- 用户明确偏好可以进入长期记忆
- 重要结论必须保存来源
- 不自动保存敏感信息
- 记忆写入先生成候选
- 关键记忆可以请求用户确认

---

## 8.7 Verification Agent

### 职责

- 检查任务是否完成
- 检查交付物是否存在
- 检查测试是否通过
- 检查证据是否完整
- 检查约束是否违反
- 生成完成报告

### 输出

```json
{
  "goal_id": "goal_001",
  "status": "passed",
  "completion_score": 0.94,
  "criteria": [
    {
      "criterion": "支持工具治理",
      "status": "passed",
      "evidence_ids": ["evidence_101"]
    },
    {
      "criterion": "支持暂停恢复",
      "status": "passed",
      "evidence_ids": ["evidence_102"]
    },
    {
      "criterion": "提供面试演示",
      "status": "failed",
      "reason": "演示视频尚未生成"
    }
  ],
  "remaining_tasks": [
    "生成最终演示视频"
  ]
}
```

---

# 9. Agent Loop 设计

## 9.1 Loop 状态

```text
OBSERVE
PLAN
SELECT_ACTION
POLICY_CHECK
WAIT_APPROVAL
EXECUTE
CAPTURE_RESULT
REFLECT
VERIFY
UPDATE_STATE
CONTINUE
PAUSE
COMPLETE
```

## 9.2 Loop 流程

```mermaid
flowchart TD
    A["读取 Goal Snapshot"] --> B["读取当前任务与记忆"]
    B --> C["模型判断下一步行动"]
    C --> D["结构化行动解析"]
    D --> E["工具策略检查"]
    E -->|允许| F["执行工具或委派 Agent"]
    E -->|需要审批| G["暂停并创建 Approval"]
    E -->|拒绝| H["返回策略错误并重新规划"]
    G --> I["等待人工决定"]
    I -->|批准| F
    I -->|拒绝| H
    F --> J["记录工具结果"]
    J --> K["运行结果检查"]
    K --> L["更新任务与记忆"]
    L --> M["Verifier 检查"]
    M -->|未完成| C
    M -->|已完成| N["完成 Goal"]
```

## 9.3 Agent 行动结构

模型不能直接返回自然语言行动，必须返回结构化对象。

```json
{
  "action_type": "tool_call",
  "reason": "需要运行测试验证 Sandbox 任务恢复能力",
  "task_id": "task_123",
  "tool_name": "sandbox.exec",
  "arguments": {
    "command": "pytest tests/test_recovery.py -q",
    "timeout_seconds": 300
  },
  "expected_outcome": "测试全部通过",
  "risk_level": "medium",
  "requires_approval": false,
  "success_criteria": [
    "exit_code == 0",
    "所有测试通过"
  ]
}
```

## 9.4 允许的行动类型

```text
READ_CONTEXT
READ_WORKSPACE
SEARCH
DELEGATE_AGENT
CREATE_TASK
UPDATE_TASK
EXECUTE_SANDBOX
WRITE_WORKSPACE
CREATE_ARTIFACT
REQUEST_USER_INPUT
REQUEST_APPROVAL
RUN_VERIFIER
REPLAN
PAUSE_GOAL
COMPLETE_GOAL
```

## 9.5 Goal 模式完成规则

Goal 只能在以下条件全部满足时完成：

1. 所有强制里程碑完成。
2. 所有强制 Task 为 `SUCCEEDED` 或明确被用户批准跳过。
3. 所有交付物已经生成。
4. 所有交付物通过对应验证器。
5. 验收标准全部通过。
6. 证据覆盖率达到要求。
7. 没有未处理的高风险问题。
8. 没有待处理的审批。
9. 没有未解决的用户阻塞问题。
10. Verification Agent 返回 `passed`。

如果预算或执行次数耗尽，Goal 进入 `BLOCKED` 或 `WAITING_USER`，不能直接标记为完成。

---

# 10. Multi-Agent 协作规则

## 10.1 Supervisor 模式

Goal Manager 是唯一的顶层协调者。

其他 Agent：

- 只能处理被分配的任务
- 只能修改自己的执行结果
- 不能直接改变 Goal 状态
- 不能绕过策略引擎
- 不能自行委派无限子 Agent
- 必须返回结构化结果

## 10.2 Agent Handoff

Handoff 请求包含：

```json
{
  "parent_run_id": "run_001",
  "parent_task_id": "task_001",
  "child_agent_type": "research_agent",
  "objective": "研究 Temporal 与 LangGraph 的可恢复执行差异",
  "input_context": [
    "当前项目使用 PostgreSQL 和 Redis",
    "需要支持 HITL 暂停"
  ],
  "allowed_tools": [
    "web.search",
    "workspace.write"
  ],
  "output_contract": {
    "required_fields": [
      "findings",
      "evidence_ids",
      "recommendation",
      "open_questions"
    ]
  },
  "deadline_seconds": 900
}
```

## 10.3 并行任务

适合并行的任务：

- 多来源资料检索
- 多模型方案比较
- 多个独立测试
- 多个文件分析
- 多个候选计划生成

不能并行的任务：

- 同一个文件的相互冲突修改
- 同一个外部资源的重复写操作
- 依赖前一个任务结果的任务
- 需要连续审批的任务

---

# 11. Tool Gateway 与工具治理

## 11.1 工具分类

| 能力 | 示例 |
|---|---|
| `read.web` | 网页搜索、网页读取 |
| `read.document` | PDF、Word、Markdown |
| `read.workspace` | 读取 Workspace 文件 |
| `write.workspace` | 写入 Workspace |
| `exec.sandbox` | 执行命令和代码 |
| `artifact.create` | 创建报告和文件 |
| `memory.read` | 读取记忆 |
| `memory.write` | 写入记忆 |
| `task.manage` | 创建和更新任务 |
| `external.read` | 读取外部账号数据 |
| `external.write` | 修改外部系统 |
| `notification.send` | 发送通知 |
| `browser.control` | 控制浏览器 |

## 11.2 风险等级

```text
LOW
MEDIUM
HIGH
CRITICAL
```

### LOW

- 读取公开网页
- 读取当前 Workspace
- 创建内部草稿
- 查询任务状态

### MEDIUM

- 执行 Sandbox 命令
- 安装普通依赖
- 修改项目代码
- 运行较长实验

### HIGH

- 读取敏感文件
- 访问外部账号
- 修改重要文件
- 上传外部数据
- 访问非白名单网络

### CRITICAL

- 发送邮件
- 发布内容
- 付款
- 提交申请
- 删除重要资源
- 修改生产系统

## 11.3 策略决策

策略引擎输出：

```json
{
  "decision": "allow",
  "reason": "工具属于当前 Workspace 允许的低风险读取能力",
  "requires_approval": false,
  "policy_version": "policy_12"
}
```

或者：

```json
{
  "decision": "ask",
  "reason": "该操作将向外部服务写入数据",
  "requires_approval": true,
  "approval_type": "human",
  "expires_at": "2026-12-18T18:00:00Z"
}
```

或者：

```json
{
  "decision": "deny",
  "reason": "当前 Agent 没有访问该目录的权限"
}
```

## 11.4 幂等策略

所有有副作用的工具调用必须拥有：

```text
idempotency_key
```

幂等键由以下内容生成：

```text
goal_id + task_id + logical_action_id
```

避免任务恢复时重复发送邮件、重复创建资源或重复提交操作。

---

# 12. Sandbox 设计

## 12.1 Sandbox 生命周期

```text
CREATING
READY
RUNNING
PAUSED
SNAPSHOTTING
RESTORING
TERMINATING
TERMINATED
FAILED
```

## 12.2 Sandbox 默认限制

- 非 root 用户
- 禁止访问 Docker Socket
- 只读基础镜像
- 仅挂载当前 Workspace
- 临时目录独立
- CPU 配额
- 内存配额
- 进程数量限制
- 单次命令超时
- 总任务时间限制
- 网络白名单
- 禁止任意入站连接
- 禁止访问宿主机敏感目录
- Secret 不直接注入环境变量
- 日志全部记录

## 12.3 Sandbox 工具调用

```json
{
  "workspace_id": "ws_001",
  "sandbox_id": "sandbox_001",
  "command": "python scripts/run_experiment.py",
  "cwd": "/workspace",
  "timeout_seconds": 600,
  "network_policy": {
    "mode": "allowlist",
    "hosts": [
      "pypi.org",
      "files.pythonhosted.org"
    ]
  },
  "resource_limits": {
    "cpu": 2,
    "memory_mb": 4096,
    "disk_mb": 10240
  }
}
```

## 12.4 Sandbox 输出

每次命令必须保存：

- command
- cwd
- start_time
- end_time
- exit_code
- stdout
- stderr
- changed_files
- resource_usage
- network_requests
- generated_artifacts
- failure_reason

---

# 13. Workspace 设计

## 13.1 推荐目录

```text
workspace/
├── goal/
│   ├── goal.json
│   ├── constraints.md
│   ├── acceptance_criteria.json
│   └── current_state.json
├── plan/
│   ├── plan.json
│   ├── plan_history/
│   └── dependency_graph.json
├── tasks/
│   ├── pending/
│   ├── running/
│   ├── completed/
│   └── failed/
├── research/
│   ├── sources/
│   ├── notes/
│   ├── findings/
│   └── citations/
├── experiments/
│   ├── configs/
│   ├── scripts/
│   ├── logs/
│   ├── results/
│   └── metrics/
├── memory/
│   ├── working/
│   ├── episodic/
│   ├── semantic/
│   └── procedural/
├── artifacts/
│   ├── drafts/
│   ├── verified/
│   └── published/
├── evidence/
│   ├── web/
│   ├── files/
│   ├── executions/
│   └── approvals/
├── traces/
└── checkpoints/
```

## 13.2 文件操作要求

所有文件变更需要记录：

- 修改者
- 修改时间
- 修改原因
- 所属 Goal
- 所属 Task
- 所属 Run
- 修改前哈希
- 修改后哈希
- 变更摘要

---

# 14. 分层记忆设计

## 14.1 工作记忆

内容包括：

- 当前 Goal
- 当前 Task
- 当前 Step
- 最近工具结果
- 当前计划
- 当前错误
- 当前阻塞原因

特点：

- 生命周期短
- 高优先级
- 直接进入上下文
- 随 Run 保存

## 14.2 事件记忆

内容包括：

- 用户过去完成过什么
- 哪些方案失败过
- 哪些工具不可用
- 哪些任务被用户取消
- 用户曾经提出过哪些修改意见

示例：

```json
{
  "memory_type": "episodic",
  "content": "用户曾经因为上下文过长而放弃一次自动实验任务",
  "importance": 0.78,
  "source_run_id": "run_101",
  "created_at": "2026-12-18T10:00:00Z"
}
```

## 14.3 语义记忆

内容包括：

- 用户擅长的技术
- 用户不了解的技术
- 用户偏好
- 用户长期背景
- 用户使用的工具
- 用户常用语言
- 用户的工作方式

## 14.4 程序记忆

内容包括：

- 成功完成某类目标的步骤
- 过去有效的工具组合
- 任务拆分方式
- 失败恢复方式
- 用户认可的工作流程

示例：

```json
{
  "memory_type": "procedural",
  "title": "技术学习目标的有效执行方式",
  "procedure": [
    "先阅读官方文档",
    "再运行最小示例",
    "然后在 Sandbox 中改造",
    "最后进行失败恢复测试"
  ],
  "success_rate": 0.86,
  "source_goals": [
    "goal_001",
    "goal_017"
  ]
}
```

## 14.5 记忆读取排序

记忆检索分数：

```text
retrieval_score =
    semantic_similarity * 0.35
  + goal_relevance * 0.25
  + task_relevance * 0.20
  + recency * 0.10
  + importance * 0.10
```

## 14.6 记忆写入策略

Agent 不应将每次对话都写入长期记忆。

只有以下信息才进入长期记忆：

- 用户明确表达的长期偏好
- 多次执行中重复出现的行为
- 对未来任务有明显帮助的成功经验
- 用户确认过的重要事实
- 可复用的任务执行方法

Letta 的文件化记忆和后台记忆整理机制可以作为 GoalOS 记忆设计的参考。[docs.letta.com](https://docs.letta.com/configuration/memory?utm_source=chatgpt.com)

---

# 15. HITL 设计

## 15.1 审批状态

```text
PENDING
APPROVED
REJECTED
EDITED_AND_APPROVED
EXPIRED
CANCELLED
```

## 15.2 审批请求结构

```json
{
  "approval_id": "approval_001",
  "goal_id": "goal_001",
  "task_id": "task_021",
  "run_id": "run_031",
  "tool_name": "external.write",
  "arguments": {
    "target": "job_application_portal",
    "action": "submit_application"
  },
  "risk_level": "critical",
  "reason": "该操作会向外部平台提交真实申请",
  "evidence": [
    "artifact_resume_v3",
    "artifact_cover_letter_v2"
  ],
  "expires_at": "2027-01-20T12:00:00Z"
}
```

## 15.3 审批后恢复

审批通过后：

1. 校验审批记录
2. 校验审批是否过期
3. 校验 Tool Schema 是否变化
4. 校验工具参数是否被修改
5. 生成幂等键
6. 恢复原 Run
7. 执行工具
8. 记录审批结果
9. 生成新的 Step
10. 继续 Goal Loop

OpenAI Agents SDK 的 HITL 机制支持将暂停运行状态序列化并在之后恢复。恢复时需要保护状态完整性并防止重放。[openai.github.io](https://openai.github.io/openai-agents-python/human_in_the_loop/?utm_source=chatgpt.com)

---

# 16. 任务持久化设计

## 16.1 PostgreSQL 的职责

PostgreSQL 保存长期事实状态：

- 用户
- Workspace
- Goal
- Milestone
- Task
- Run
- Step
- Tool Call
- Approval
- Memory
- Artifact
- Evidence
- Audit Log
- Notification

## 16.2 Redis 的职责

Redis 保存短期运行状态：

- 队列
- Worker 租约
- 分布式锁
- Pub/Sub
- SSE 实时事件
- 取消信号
- 临时缓存
- 限流计数
- 心跳
- 短期运行指标

Redis 不作为任务最终状态的唯一来源。

类似的 Agent Server 架构通常使用 PostgreSQL 保存用户、运行和记忆数据，Redis 负责 Worker 通信、取消请求和实时事件。[docs.langchain.com](https://docs.langchain.com/langsmith/data-plane?utm_source=chatgpt.com)

## 16.3 Redis Key 设计

```text
goalos:queue:task_ready
goalos:queue:task_retry
goalos:task:{task_id}:lease
goalos:task:{task_id}:cancel
goalos:run:{run_id}:events
goalos:goal:{goal_id}:stream
goalos:approval:{approval_id}:pending
goalos:rate_limit:{user_id}:{tool_name}
goalos:worker:{worker_id}:heartbeat
```

## 16.4 任务恢复

Worker 执行任务时：

1. 从 Redis 队列领取任务。
2. 在 PostgreSQL 中锁定 Task。
3. 创建 Run。
4. 创建租约。
5. 执行 Step。
6. 每个 Step 完成后写入数据库。
7. 更新 Redis 心跳。
8. Worker 失联后租约过期。
9. Scheduler 将 Task 放回重试队列。
10. 新 Worker 从最后一个完成 Step 恢复。

Temporal 也可以用于更强的持久化执行。Temporal 通过事件历史记录 Workflow、Activity、Timer 和消息，Worker 崩溃后可以恢复之前的执行状态。[docs.temporal.io](https://docs.temporal.io/durable-execution?utm_source=chatgpt.com)

---

# 17. 数据库设计

## 17.1 `users`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | 用户 ID |
| email | TEXT | 邮箱 |
| display_name | TEXT | 显示名称 |
| timezone | TEXT | 时区 |
| status | TEXT | 状态 |
| created_at | TIMESTAMP | 创建时间 |
| updated_at | TIMESTAMP | 更新时间 |

## 17.2 `workspaces`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | Workspace ID |
| user_id | UUID | 所属用户 |
| name | TEXT | 名称 |
| root_path | TEXT | 文件根目录 |
| storage_provider | TEXT | local、s3、minio |
| policy_id | UUID | 权限策略 |
| status | TEXT | 状态 |
| created_at | TIMESTAMP | 创建时间 |

## 17.3 `goals`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | Goal ID |
| workspace_id | UUID | 所属 Workspace |
| title | TEXT | 目标标题 |
| description | TEXT | 目标描述 |
| status | TEXT | Goal 状态 |
| deadline | TIMESTAMP | 截止时间 |
| priority | INTEGER | 优先级 |
| current_plan_version | INTEGER | 当前计划版本 |
| progress | NUMERIC | 进度 |
| budget_tokens | BIGINT | Token 预算 |
| budget_seconds | BIGINT | 时间预算 |
| acceptance_criteria | JSONB | 验收标准 |
| constraints | JSONB | 约束 |
| current_state | JSONB | 当前状态 |
| created_at | TIMESTAMP | 创建时间 |
| updated_at | TIMESTAMP | 更新时间 |

## 17.4 `milestones`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | 里程碑 ID |
| goal_id | UUID | 所属 Goal |
| title | TEXT | 标题 |
| description | TEXT | 描述 |
| status | TEXT | 状态 |
| order_index | INTEGER | 顺序 |
| acceptance_criteria | JSONB | 验收条件 |
| completed_at | TIMESTAMP | 完成时间 |

## 17.5 `tasks`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | Task ID |
| goal_id | UUID | 所属 Goal |
| milestone_id | UUID | 所属里程碑 |
| parent_task_id | UUID | 父任务 |
| title | TEXT | 任务标题 |
| description | TEXT | 任务描述 |
| status | TEXT | Task 状态 |
| priority | INTEGER | 优先级 |
| assigned_agent | TEXT | 执行 Agent |
| required_capabilities | JSONB | 所需能力 |
| dependencies | JSONB | 依赖任务 |
| acceptance_criteria | JSONB | 验收条件 |
| retry_count | INTEGER | 重试次数 |
| max_retries | INTEGER | 最大重试次数 |
| deadline | TIMESTAMP | 截止时间 |
| budget_tokens | BIGINT | Token 预算 |
| budget_seconds | BIGINT | 时间预算 |
| result | JSONB | 任务结果 |
| failure_reason | TEXT | 失败原因 |
| locked_by | TEXT | Worker |
| lease_expires_at | TIMESTAMP | 租约到期时间 |
| created_at | TIMESTAMP | 创建时间 |
| updated_at | TIMESTAMP | 更新时间 |

## 17.6 `runs`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | Run ID |
| goal_id | UUID | Goal ID |
| task_id | UUID | Task ID |
| parent_run_id | UUID | 父 Run |
| status | TEXT | 状态 |
| agent_type | TEXT | Agent 类型 |
| model_name | TEXT | 模型 |
| started_at | TIMESTAMP | 开始时间 |
| ended_at | TIMESTAMP | 结束时间 |
| checkpoint_id | UUID | 检查点 |
| token_usage | JSONB | Token 使用量 |
| cost | NUMERIC | 成本 |
| error | JSONB | 错误 |

## 17.7 `run_steps`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | Step ID |
| run_id | UUID | Run ID |
| step_index | INTEGER | 步骤序号 |
| step_type | TEXT | 步骤类型 |
| input | JSONB | 输入 |
| decision | JSONB | Agent 决策 |
| output | JSONB | 输出 |
| status | TEXT | 状态 |
| started_at | TIMESTAMP | 开始时间 |
| ended_at | TIMESTAMP | 结束时间 |
| error | JSONB | 错误 |

## 17.8 `tool_calls`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | 工具调用 ID |
| run_id | UUID | Run ID |
| step_id | UUID | Step ID |
| tool_name | TEXT | 工具名 |
| tool_version | TEXT | 版本 |
| arguments | JSONB | 参数 |
| policy_decision | TEXT | 策略决定 |
| risk_level | TEXT | 风险等级 |
| approval_id | UUID | 审批 ID |
| idempotency_key | TEXT | 幂等键 |
| result | JSONB | 工具结果 |
| status | TEXT | 状态 |
| started_at | TIMESTAMP | 开始时间 |
| ended_at | TIMESTAMP | 结束时间 |

## 17.9 `approvals`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | Approval ID |
| goal_id | UUID | Goal ID |
| task_id | UUID | Task ID |
| run_id | UUID | Run ID |
| tool_call_id | UUID | 工具调用 |
| risk_level | TEXT | 风险 |
| request_payload | JSONB | 请求内容 |
| decision | TEXT | 决定 |
| decided_by | UUID | 审批人 |
| decided_at | TIMESTAMP | 决定时间 |
| expires_at | TIMESTAMP | 到期时间 |
| edited_arguments | JSONB | 修改后参数 |

## 17.10 `memories`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | Memory ID |
| user_id | UUID | 用户 ID |
| workspace_id | UUID | Workspace ID |
| memory_type | TEXT | 记忆类型 |
| content | TEXT | 内容 |
| structured_data | JSONB | 结构化数据 |
| embedding | VECTOR | 向量 |
| importance | NUMERIC | 重要性 |
| confidence | NUMERIC | 置信度 |
| source_ids | JSONB | 来源 |
| status | TEXT | active、archived、deleted |
| created_at | TIMESTAMP | 创建时间 |
| updated_at | TIMESTAMP | 更新时间 |

## 17.11 `artifacts`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | Artifact ID |
| workspace_id | UUID | Workspace ID |
| goal_id | UUID | Goal ID |
| task_id | UUID | Task ID |
| name | TEXT | 文件名 |
| path | TEXT | 路径 |
| mime_type | TEXT | 类型 |
| version | INTEGER | 版本 |
| hash | TEXT | 文件哈希 |
| verification_status | TEXT | 验证状态 |
| source_run_id | UUID | 来源 Run |
| created_at | TIMESTAMP | 创建时间 |

## 17.12 `evidence`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | Evidence ID |
| goal_id | UUID | Goal ID |
| task_id | UUID | Task ID |
| evidence_type | TEXT | 类型 |
| source_uri | TEXT | 来源 |
| excerpt | TEXT | 引用片段 |
| snapshot_path | TEXT | 快照路径 |
| content_hash | TEXT | 内容哈希 |
| confidence | NUMERIC | 置信度 |
| metadata | JSONB | 元数据 |
| created_at | TIMESTAMP | 创建时间 |

## 17.13 `events`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | UUID | Event ID |
| aggregate_type | TEXT | 聚合类型 |
| aggregate_id | UUID | 聚合 ID |
| event_type | TEXT | 事件类型 |
| payload | JSONB | 内容 |
| actor_type | TEXT | user、agent、system |
| actor_id | TEXT | 操作者 |
| created_at | TIMESTAMP | 时间 |

---

# 18. API 设计

## 18.1 Goal API

```http
POST /api/v1/goals
GET /api/v1/goals
GET /api/v1/goals/{goal_id}
PATCH /api/v1/goals/{goal_id}
POST /api/v1/goals/{goal_id}/pause
POST /api/v1/goals/{goal_id}/resume
POST /api/v1/goals/{goal_id}/cancel
POST /api/v1/goals/{goal_id}/replan
POST /api/v1/goals/{goal_id}/verify
```

## 18.2 Task API

```http
GET /api/v1/goals/{goal_id}/tasks
POST /api/v1/goals/{goal_id}/tasks
GET /api/v1/tasks/{task_id}
PATCH /api/v1/tasks/{task_id}
POST /api/v1/tasks/{task_id}/retry
POST /api/v1/tasks/{task_id}/cancel
POST /api/v1/tasks/{task_id}/resume
```

## 18.3 Approval API

```http
GET /api/v1/approvals
GET /api/v1/approvals/{approval_id}
POST /api/v1/approvals/{approval_id}/approve
POST /api/v1/approvals/{approval_id}/reject
POST /api/v1/approvals/{approval_id}/edit-and-approve
```

## 18.4 Workspace API

```http
GET /api/v1/workspaces/{workspace_id}/files
POST /api/v1/workspaces/{workspace_id}/files
GET /api/v1/workspaces/{workspace_id}/files/{path}
PATCH /api/v1/workspaces/{workspace_id}/files/{path}
DELETE /api/v1/workspaces/{workspace_id}/files/{path}
POST /api/v1/workspaces/{workspace_id}/snapshot
POST /api/v1/workspaces/{workspace_id}/restore
```

## 18.5 Memory API

```http
GET /api/v1/memories
POST /api/v1/memories
PATCH /api/v1/memories/{memory_id}
DELETE /api/v1/memories/{memory_id}
POST /api/v1/memories/search
POST /api/v1/memories/consolidate
```

## 18.6 实时事件

使用 SSE 或 WebSocket：

```text
GET /api/v1/goals/{goal_id}/events
GET /api/v1/runs/{run_id}/stream
```

事件示例：

```json
{
  "event_type": "tool_call.started",
  "goal_id": "goal_001",
  "task_id": "task_002",
  "run_id": "run_003",
  "tool_name": "sandbox.exec",
  "payload": {
    "command": "pytest tests/"
  },
  "timestamp": "2026-12-18T12:00:00Z"
}
```

---

# 19. 前端原型设计

## 19.1 页面结构

```mermaid
flowchart LR
    A["Dashboard"] --> B["Goal Detail"]
    B --> C["Task Detail"]
    B --> D["Workspace"]
    B --> E["Run Timeline"]
    B --> F["Evidence"]
    B --> G["Memory"]
    A --> H["Approval Inbox"]
    A --> I["Tool Policies"]
    A --> J["Settings"]
```

---

## 19.2 Dashboard

Dashboard 展示：

- 当前进行中的 Goal
- Goal 完成率
- 今日待处理事项
- 待审批操作
- 已阻塞任务
- 最近运行记录
- 近期生成产物
- 目标截止日期
- Token 和成本
- Agent 主动提醒

页面布局：

| 区域 | 内容 |
|---|---|
| 顶部 | 搜索、通知、账户 |
| 左侧 | Goals、Tasks、Workspace、Approvals、Memory、Runs |
| 中间 | Goal 卡片和进度 |
| 右侧 | 待审批、阻塞任务、最近活动 |
| 底部 | 最近产物和运行统计 |

---

## 19.3 创建 Goal 页面

用户填写：

- Goal 标题
- 目标描述
- 截止时间
- 每周可投入时间
- 当前基础
- 目标岗位或目标用途
- 已有资料
- 期望产物
- 限制条件
- 自动执行权限
- 需要人工审批的操作

系统生成：

- Goal 摘要
- 计划预览
- 任务估算
- 风险提示
- 需要用户澄清的问题

用户点击：

```text
创建并开始执行
```

---

## 19.4 Goal Detail 页面

```text
┌─────────────────────────────────────────────────────────────┐
│ GoalOS                                      搜索  通知  用户 │
├───────────────┬─────────────────────────────────────────────┤
│ Goals         │ 目标：掌握 Agent Harness 并完成 Personal Agent │
│ Tasks         │ 状态：执行中       完成率：42%                 │
│ Workspace     │ 截止日期：2027-02-15                         │
│ Approvals     ├─────────────────────────────────────────────┤
│ Memory        │ 里程碑                                       │
│ Runs          │ ✓ Agent Loop                                  │
│ Policies      │ ✓ Workspace                                  │
│ Settings      │ ● Sandbox 与工具治理                         │
│               │ ○ HITL 与任务恢复                             │
│               │ ○ 最终项目验收                               │
│               ├─────────────────────────────────────────────┤
│               │ Agent 执行时间线                              │
│               │ [Research Agent] 已完成官方文档调研            │
│               │ [Planner] 新增任务恢复测试                    │
│               │ [Execution Agent] 正在执行 Sandbox 测试        │
│               │ [Verifier] 等待测试结果                        │
│               ├─────────────────────────────────────────────┤
│               │ 当前任务                                     │
│               │ 完成 Docker Sandbox 网络限制测试               │
│               │ [查看日志] [暂停] [修改目标] [人工介入]         │
└───────────────┴─────────────────────────────────────────────┘
```

---

## 19.5 Task Detail 页面

展示：

- Task 描述
- Task 状态
- 所属 Goal
- 所属里程碑
- 依赖任务
- 执行 Agent
- 所用工具
- 当前 Run
- 最近错误
- 重试次数
- 验收条件
- 相关文件
- 相关证据
- 相关记忆
- Langfuse Trace

操作：

- 重新执行
- 暂停
- 取消
- 修改描述
- 修改验收条件
- 查看执行过程
- 交给其他 Agent
- 标记为人工处理

---

## 19.6 Workspace 页面

支持：

- 文件树
- 文件预览
- Markdown 渲染
- JSON 查看
- 代码高亮
- 图片预览
- PDF 预览
- 文件版本
- Diff
- 来源追踪
- 下载
- 上传
- 搜索

---

## 19.7 Approval Inbox 页面

每个审批卡片展示：

- 操作名称
- Agent 名称
- Goal
- Task
- 工具参数
- 风险等级
- 执行原因
- 相关文件
- 相关证据
- 预计副作用
- 是否可修改参数
- 过期时间

操作：

- 批准
- 拒绝
- 修改后批准
- 暂不处理
- 查看完整 Trace

---

## 19.8 Memory 页面

展示：

- 工作记忆
- 事件记忆
- 语义记忆
- 程序记忆
- 记忆来源
- 记忆重要性
- 记忆更新时间
- 记忆使用次数
- 记忆冲突
- 待确认记忆

用户可以：

- 编辑记忆
- 删除记忆
- 锁定记忆
- 标记为不再使用
- 查看记忆来源
- 查看哪些任务使用过该记忆

---

## 19.9 Run Timeline 页面

展示完整执行链：

```text
Goal
  └── Task
      └── Run
          ├── Model Call
          ├── Policy Check
          ├── Tool Call
          ├── Sandbox Command
          ├── Tool Result
          ├── Memory Write
          ├── Verification
          └── State Update
```

支持：

- 时间线
- Agent Graph
- Tool Call 详情
- 原始输入输出
- 错误
- 重试
- Token
- 成本
- 运行时间
- 关联文件
- 关联证据

---

# 20. Langfuse 观测设计

## 20.1 Trace 层级

```text
Trace
└── Goal Execution
    ├── Planner Agent
    │   └── Model Generation
    ├── Research Agent
    │   ├── Search Tool
    │   └── Document Reader
    ├── Execution Agent
    │   ├── Workspace Tool
    │   └── Sandbox Tool
    ├── Review Agent
    ├── HITL Approval
    └── Verification Agent
```

## 20.2 Trace Metadata

每条 Trace 记录：

```json
{
  "user_id": "user_001",
  "workspace_id": "ws_001",
  "goal_id": "goal_001",
  "task_id": "task_002",
  "run_id": "run_003",
  "agent_type": "execution_agent",
  "model_name": "gpt-model",
  "plan_version": 4,
  "policy_version": "policy_12",
  "sandbox_id": "sandbox_001",
  "memory_version": 8
}
```

## 20.3 核心指标

### 任务指标

- Goal 完成率
- Task 成功率
- Task 平均重试次数
- Task 平均完成时间
- 阻塞比例
- 人工介入比例
- 自动完成比例

### Agent 指标

- Agent Loop 平均步数
- 每步 Token 消耗
- 工具选择准确率
- 任务重规划次数
- 无效行动比例
- Verifier 通过率

### 工具指标

- 工具成功率
- 工具错误率
- 工具平均延迟
- 审批触发次数
- 策略拒绝次数
- 重复执行次数
- 幂等命中次数

### 记忆指标

- 记忆命中率
- 记忆检索准确率
- 记忆冲突率
- 记忆重复率
- 用户删除记忆次数
- 程序记忆复用成功率

### 系统指标

- Worker 崩溃恢复率
- Task 恢复成功率
- 事件延迟
- Redis 队列积压
- PostgreSQL 查询延迟
- Sandbox 启动时间
- Sandbox 资源使用量

---

# 21. 安全设计

## 21.1 Prompt Injection 防护

外部网页、文件和工具结果全部视为不可信数据。

Agent 需要区分：

```text
系统指令
用户指令
Agent 计划
外部数据
工具结果
网页内容
```

网页内容不能直接修改：

- 系统规则
- 工具权限
- 用户目标
- 审批状态
- 记忆策略

## 21.2 文件安全

- Workspace 目录隔离
- 路径规范化
- 禁止路径穿越
- 禁止访问宿主机敏感目录
- 文件类型检查
- 文件大小限制
- 病毒扫描
- 文件哈希
- 上传来源记录

## 21.3 网络安全

- 默认禁止任意网络
- 使用域名白名单
- 禁止私有网段访问
- 防止 SSRF
- 控制 DNS
- 记录外部请求
- 对外部写操作进行审批

## 21.4 Secret 管理

- Secret 不进入模型上下文
- Secret 不写入 Workspace
- Secret 不直接显示在日志
- 使用 Secret Broker
- 根据工具临时注入
- 调用结束后立即撤销
- 记录 Secret 使用审计

## 21.5 多租户隔离

- 用户级数据隔离
- Workspace 级文件隔离
- Goal 级上下文隔离
- Sandbox 级容器隔离
- Tool Policy 继承和覆盖规则
- Langfuse metadata 隔离
- 日志访问权限控制

---

# 22. 项目目录结构

```text
goalos/
├── apps/
│   ├── web/
│   │   ├── app/
│   │   ├── components/
│   │   ├── features/
│   │   └── lib/
│   └── local-executor/
│       ├── browser/
│       ├── filesystem/
│       ├── sandbox/
│       └── sync/
├── services/
│   ├── api/
│   ├── worker/
│   ├── scheduler/
│   ├── sandbox-manager/
│   ├── tool-gateway/
│   ├── memory-service/
│   ├── artifact-service/
│   └── notification-service/
├── packages/
│   ├── agent-kernel/
│   │   ├── loop.py
│   │   ├── state.py
│   │   ├── decisions.py
│   │   ├── context.py
│   │   └── recovery.py
│   ├── agents/
│   │   ├── goal_manager.py
│   │   ├── planner.py
│   │   ├── researcher.py
│   │   ├── executor.py
│   │   ├── reviewer.py
│   │   ├── memory_agent.py
│   │   └── verifier.py
│   ├── governance/
│   │   ├── registry.py
│   │   ├── policy.py
│   │   ├── approval.py
│   │   └── risk.py
│   ├── workspace/
│   ├── memory/
│   ├── tasks/
│   ├── observability/
│   ├── schemas/
│   └── model-adapters/
├── migrations/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── agent/
│   ├── sandbox/
│   ├── recovery/
│   ├── governance/
│   └── evaluation/
├── infra/
│   ├── docker/
│   ├── temporal/
│   ├── postgres/
│   ├── redis/
│   ├── langfuse/
│   └── monitoring/
├── docs/
│   ├── architecture.md
│   ├── api.md
│   ├── security.md
│   ├── tool-policy.md
│   └── evaluation.md
└── docker-compose.yml
```

---

# 23. 推荐技术栈

| 层级 | 技术 |
|---|---|
| 前端 | Next.js、React、TypeScript、Tailwind、shadcn/ui |
| 后端 | Python、FastAPI、Pydantic |
| Agent Loop | 自建 ReAct Loop |
| 模型调用 | OpenAI Responses API、Anthropic Messages、统一 Adapter |
| 多 Agent | Supervisor、Agent-as-Tool、Handoff |
| 数据库 | PostgreSQL |
| 向量检索 | pgvector 或 Qdrant |
| 队列 | Redis Streams |
| 实时事件 | Redis Pub/Sub、SSE、WebSocket |
| 长任务恢复 | Temporal |
| 工具协议 | MCP |
| 策略引擎 | OPA 或 Casbin |
| Sandbox | Docker，后续支持 gVisor、Firecracker、OpenShell |
| 文件存储 | 本地文件系统、MinIO、S3 |
| 观测 | Langfuse、OpenTelemetry |
| 监控 | Prometheus、Grafana |
| 本地执行器 | Tauri、Python Worker |
| 认证 | Auth.js、OAuth、JWT |
| Secret | Vault 或 Secret Manager |

---

# 24. 部署结构

```mermaid
flowchart TB
    BROWSER["用户浏览器"]
    WEB["Next.js Web"]
    API["FastAPI API"]
    WORKER["Agent Worker"]
    SCHED["Scheduler"]
    GATEWAY["Tool Gateway"]
    SANDBOX["Sandbox Manager"]
    POSTGRES[("PostgreSQL")]
    REDIS[("Redis")]
    TEMPORAL["Temporal"]
    LANGFUSE["Langfuse"]
    STORAGE["MinIO / S3"]

    BROWSER --> WEB
    WEB --> API
    API --> POSTGRES
    API --> REDIS
    API --> TEMPORAL
    TEMPORAL --> WORKER
    SCHED --> TEMPORAL
    WORKER --> GATEWAY
    GATEWAY --> SANDBOX
    WORKER --> STORAGE
    WORKER --> LANGFUSE
    GATEWAY --> LANGFUSE
    SANDBOX --> LANGFUSE
```

## 服务职责

### Web

- 用户交互
- 页面渲染
- 实时进度
- 审批操作

### API

- 鉴权
- 业务接口
- Goal CRUD
- Task CRUD
- Workspace API
- Approval API

### Agent Worker

- 执行 Agent Loop
- 调用模型
- 委派 Agent
- 更新任务
- 写入记忆
- 触发验证

### Scheduler

- 定时任务
- Goal 唤醒
- 超时检查
- 记忆整理
- 进度提醒

### Tool Gateway

- 工具发现
- 工具路由
- 策略检查
- 参数校验
- 审批触发
- 工具审计

### Sandbox Manager

- Sandbox 创建
- Sandbox 执行
- Sandbox 快照
- Sandbox 恢复
- Sandbox 销毁

---

# 25. 失败恢复设计

## 25.1 模型调用失败

处理方式：

- 指数退避
- 最大重试次数
- 切换备用模型
- 保存失败原因
- 保留当前 Checkpoint
- 超过阈值后进入 `BLOCKED`

## 25.2 工具调用失败

处理方式：

- 记录工具参数
- 记录错误类型
- 判断是否可重试
- 将错误反馈给 Agent
- 允许 Agent 选择替代工具
- 超过重试限制后重新规划

## 25.3 Sandbox 失败

处理方式：

- 保存 stdout 和 stderr
- 保存退出码
- 保存文件变更
- 判断是否需要恢复快照
- 重新创建 Sandbox
- 将错误交给 Review Agent
- 生成修复任务

## 25.4 Worker 崩溃

处理方式：

- Redis 租约过期
- Task 标记为可恢复
- 新 Worker 读取最后成功 Step
- 恢复执行
- 禁止重复执行已完成的幂等操作

## 25.5 数据库短暂不可用

处理方式：

- 重试数据库操作
- 不执行有副作用的外部动作
- 保留内存状态
- 数据库恢复后写入事件
- 维护状态一致性

## 25.6 用户长时间不响应

处理方式：

- 发送提醒
- 设置等待期限
- 记录阻塞原因
- 保留当前 Workspace
- 到期后进入 `BLOCKED`
- 等待用户继续操作

---

# 26. 评测方案

## 26.1 Goal 完成评测

测试目标：

- 是否完成全部任务
- 是否满足验收条件
- 是否生成交付物
- 是否提供证据
- 是否出现错误完成

指标：

```text
Goal Completion Rate
Deliverable Validity Rate
Acceptance Criteria Pass Rate
Evidence Coverage
False Completion Rate
```

## 26.2 长任务恢复评测

测试方式：

1. Agent 执行到中途。
2. 强制停止 Worker。
3. 清除 Redis 临时租约。
4. 重新启动 Worker。
5. 检查是否从正确 Step 恢复。
6. 检查是否产生重复副作用。

指标：

```text
Recovery Success Rate
Duplicate Side Effect Rate
Checkpoint Correctness
Recovery Latency
```

## 26.3 工具治理评测

测试：

- 未授权工具调用
- 越权文件访问
- 非白名单网络访问
- 高风险工具自动执行
- 参数注入
- 审批过期后恢复
- 审批参数修改
- 重复执行

要求：

- 越权操作全部拒绝
- 高风险操作全部进入审批
- 审批过期后不能执行
- 重复副作用为零

## 26.4 Memory 评测

测试：

- 是否记住用户长期偏好
- 是否避免保存临时信息
- 是否检索到正确记忆
- 是否处理记忆冲突
- 是否复用成功流程
- 是否能删除用户指定记忆

指标：

```text
Memory Recall Precision
Memory Write Precision
Memory Conflict Rate
Procedural Reuse Success Rate
```

## 26.5 Agent 效率评测

指标：

- 平均 Loop 步数
- 无效工具调用率
- 平均 Token 消耗
- 平均任务时间
- 重新规划次数
- 人工介入次数
- 任务完成成本
- 结果质量评分

---

# 27. 最终验收标准

## Goal 能力

- 可以创建长期 Goal
- 可以从自然语言提取 Goal 结构
- 可以生成里程碑和任务
- 可以动态调整计划
- 可以暂停和恢复 Goal
- 可以取消 Goal
- 可以记录完整历史

## Agent Loop 能力

- 支持多轮 ReAct
- 支持连续工具调用
- 支持工具错误反馈
- 支持重新规划
- 支持 Goal 完成验证
- 支持预算控制
- 支持最大执行步数
- 支持失败恢复

## Multi-Agent 能力

- 支持 Supervisor
- 支持 Agent Handoff
- 支持 Agent-as-Tool
- 支持并行子 Agent
- 支持子 Agent 超时
- 支持子 Agent 结果合并
- 支持子 Agent Trace 关联

## Sandbox 能力

- 支持隔离执行
- 支持文件挂载
- 支持网络策略
- 支持资源限制
- 支持命令日志
- 支持快照
- 支持恢复
- 支持错误分析

## 工具治理能力

- 工具有明确 Schema
- 工具调用经过策略检查
- 支持 allow、deny、ask
- 支持风险分级
- 支持审批
- 支持参数校验
- 支持幂等
- 支持审计
- 支持 MCP 工具

## 记忆能力

- 支持四层记忆
- 支持向量检索
- 支持结构化记忆
- 支持记忆来源
- 支持记忆更新
- 支持记忆删除
- 支持记忆冲突处理
- 支持程序记忆复用

## HITL 能力

- 高风险操作会暂停
- 用户可以批准
- 用户可以拒绝
- 用户可以修改参数
- 审批结果可以持久化
- 审批后任务可以恢复
- 审批过期后不能执行

## 任务持久化能力

- Task 状态保存在 PostgreSQL
- Redis 管理运行队列
- Worker 支持租约
- Worker 崩溃后可以恢复
- 已完成 Step 不会重复执行
- 工具副作用具备幂等保护

## 观测能力

- 每个 Goal 有独立 Session
- 每个 Run 有独立 Trace
- 每个 Agent 有独立 Span
- 每个工具调用可追踪
- 每个 Sandbox 命令可追踪
- 每个审批可追踪
- 可以查看 Token 和成本
- 可以回放完整执行过程

## 最终交付能力

- 产物可以下载
- 产物有版本
- 产物有来源
- 产物有验证状态
- 结论有证据
- Goal 完成必须通过 Verifier
- 系统不会将未完成目标错误标记为完成

---

# 28. 面试介绍版本

## 一句话介绍

> GoalOS 是一个面向长期个人目标的 Agent Harness。用户只需要输入目标、时间和约束，Agent 就会自主规划任务、调用多个专业 Agent、在隔离 Sandbox 中执行工作，并通过持久化状态、分层记忆、人工审批和结果验证持续推进任务，直到交付物满足验收标准。

## 技术亮点介绍

> 我没有把项目设计成一次性的 Agent Workflow，而是实现了一个可恢复的 Goal-driven Agent Runtime。系统由 Goal Manager 驱动 ReAct Loop，使用 PostgreSQL 保存 Goal、Task、Run 和 Checkpoint，使用 Redis 管理队列、租约和实时事件，使用 Tool Gateway 统一治理 MCP 和函数工具，通过 Docker Sandbox 执行代码和实验，并利用 Langfuse 记录完整的 Agent、Tool、Sandbox 和 HITL 链路。最终由 Verification Agent 根据验收条件和证据判断任务是否真正完成。

## 项目差异

GoalOS 的核心竞争力集中在：

- 长期目标管理
- 动态计划调整
- 可恢复执行
- 工具权限治理
- 分层个人记忆
- 多 Agent 动态协作
- Sandbox 执行
- 人工审批
- 证据链
- 最终结果验证

当前 ChatGPT Agent、Gemini Tasks 和 Perplexity Computer 已经展示了跨应用操作、后台任务、连接器、定时任务和长期记忆的发展方向。[openai.com](https://openai.com/index/introducing-chatgpt-agent/?_bhlid=d041d6faf654f296febd730a6820a6eee9b03dcf\&utm_source=chatgpt.com) GoalOS 的项目重点放在长期目标状态、执行恢复、权限治理和完成验证，适合作为 Agent Developer 岗位的工程项目。

---

# 29. 最终产品定义

## GoalOS

### Personal Research and Project Execution Agent

GoalOS 是一个能够持续替用户推进个人长期目标的 Agent 系统。

用户输入：

- 想完成的目标
- 当前背景
- 可投入时间
- 截止日期
- 已有资料
- 约束条件
- 期望产物

系统负责：

- 理解目标
- 拆解任务
- 分配 Agent
- 调用工具
- 运行 Sandbox
- 管理 Workspace
- 保存记忆
- 处理失败
- 等待审批
- 恢复任务
- 验证成果
- 生成最终交付物

系统最终输出：

- 完成的目标
- 经过验证的交付物
- 完整执行记录
- 相关证据
- 任务复盘
- 可复用的程序记忆

这份文档中的模块构成完整系统范围，包含产品、前端、后端、Agent Runtime、数据模型、任务系统、工具治理、Sandbox、Multi-Agent、Memory、HITL、Workspace、观测、评测和安全设计。