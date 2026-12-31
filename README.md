<h1 align="center">
  <img src="assets/inchward.png" width="32" alt=""> 寸进 Skill
</h1>

<p align="center">让 AI 助手把目标拆成今天能做的事。</p>

<p align="center">
  <a href="https://inchward.com/"><strong>寸进官网</strong></a> ·
  <a href="https://inchward.com/login">登录</a> ·
  <a href="#快速开始">快速开始</a> ·
  <a href="https://github.com/laosanyuan/inchward_skill/archive/refs/heads/master.zip">下载 ZIP</a>
</p>

<p align="center">
  <a href="https://inchward.com/#mcp"><img src="assets/mcp.webp" width="600" alt="寸进接入示意。助手把一期播客拆成三项任务，录音和制作封面可同时进行，两项完成后才能发布。"></a>
  <br>
  <sub>录音和封面都完成，才能发布。<a href="https://inchward.com/#mcp">官网接入示意</a></sub>
</p>

## 快速开始

**想先看看寸进？** 在[官网](https://inchward.com/)点「体验演示」，或[直接打开演示工作台](https://inchward.com/projects?demo=1)。演示无需注册，不能创建令牌。

**想让助手操作你的寸进账号？** 先安装 Skill，再通过 MCP 连接账号。如果已经连好寸进 MCP，安装后就可以[查一个目标](#第一次使用)。

### 1. 在 AI 助手里安装 Skill

如果你的助手支持从 GitHub 安装 Agent Skills，复制这段话发给它。

```text
请从以下 GitHub 仓库安装寸进 Skill
laosanyuan/inchward_skill
只安装 skills/inchward 文件夹。
保留 MCP 配置，不读写寸进账号。
```

<details>
<summary><strong>手动安装或更新</strong></summary>

1. [下载仓库 ZIP](https://github.com/laosanyuan/inchward_skill/archive/refs/heads/master.zip)，解压后打开 `skills` 目录。
2. 将整个 [inchward 文件夹](skills/inchward) 复制到助手的技能目录。保留 `SKILL.md`、`agents`、`references` 和 `scripts`。更新前先备份自己的改动，再整体替换文件夹。
3. 使用 Cindy 时，可将 `inchward` 放进用户主目录下的 `.agents/skills/`。最终路径应为 `~/.agents/skills/inchward/SKILL.md`。Windows 上的 `~` 指用户主目录。

</details>

重新打开会话，在可用技能中找到 `inchward`。此时就可以让助手整理你发来的纪要。要查询或修改账号里的记录，还需连接寸进的 MCP 服务。

### 2. 在寸进官网授权，再连接助手

先确认助手支持添加远程 MCP 服务和 Bearer 认证。

1. 在官网点 **开始规划**，或直接[登录或注册寸进](https://inchward.com/login)。登录后打开 [设置](https://inchward.com/settings) → **MCP 用量与令牌**。
2. 点 **新建令牌**，填一个好认的名称，再点 **创建令牌**。保留「令牌创建成功」窗口，方便下一步分别复制服务地址和令牌。
3. 回到助手，添加远程 MCP 服务。名称可填 `inchward`，传输方式选 `Streamable HTTP`，服务地址填下面这一行。

   ```text
   https://inchward.com/api/mcp
   ```

4. 按助手提供的输入框选择一种认证方式，再保存连接并刷新工具列表。

   - **Bearer Token**　只粘贴令牌，不加 `Bearer` 前缀。
   - **自定义请求头**　名称填 `Authorization`，值填 `Bearer`、一个空格和令牌。

> [!IMPORTANT]
> **完整令牌只显示一次。** 持有令牌的助手可以读写账号数据。令牌只填在可信助手的连接设置里，别发到聊天或 GitHub Issue，也别让它出现在截图中。每个账号同时只能有一个有效令牌，撤销后原连接立即失效。

需要对照官网操作时，登录后打开 [MCP 配置说明](https://inchward.com/settings/mcp-help)，也可以在「MCP 用量与令牌」中点 **查看详细配置说明**。

## 第一次使用

新开一个会话，先发一句只读请求。

> 帮我在寸进里查一个目标，列出它的阶段。没有目标就告诉我，不要新建或修改任何记录。

把回答和 [寸进工作台](https://inchward.com/projects) 对照一下。新账号返回空列表也正常。想确认助手确实访问了账号，可以在 **设置 → MCP 用量与令牌 → 最近调用记录** 查看 `goals.list` 是否成功。

### 从一句话到三项任务

以页首的播客为例。把目标和阶段换成自己工作台里已有的名称，先让助手列草案。

> 帮我规划寸进里的「第一期播客」。内容制作阶段要录制音频 1 小时、制作封面 30 分钟。两件都做好后，上线发布阶段才能发布播客，预计 15 分钟。先给我看计划，别写入。

确认先后顺序和估时后，再告诉助手要写入哪些任务。如果开启了四象限，请一并确认每项任务的重要性和紧急程度。

> 按这份计划录入寸进。已有的不要重复建，写完帮我核对发布任务的前置条件。

回到工作台，打开「发布播客」，核对它是否同时列出了「录制音频」和「制作封面」两项前置。录音完成后还可以问「为什么还不能发布？」

### 日常可以这样问

| 场景 | 发给助手的话 |
| --- | --- |
| 安排今天 | 我有半小时。看看寸进里哪些事已经能开始，选一件做得完的。先别改排期。 |
| 记录待办 | 在寸进记一条独立待办，明天取快递，预计 15 分钟，紧急但不重要。 |
| 调整计划 | 周五前每天能投入一小时。算算这个目标还差多少时间，没估时的单独列出。 |
| 暂停计时 | 暂停寸进里正在计时的「制作封面」，告诉我累计用了多久。 |
| 断线续建 | 刚才导入纪要时断线了。先核对这次已建的任务和前置，只补能确认缺少的。 |
| 校准估时 | 对比最近几次同类任务的预估和实际用时，建议这次预留多久。不要改原估时。 |

## 常见问题

<details>
<summary><strong>为什么点设置回到首页，或助手提示未授权？</strong></summary>

设置和配置说明需要登录。请先在同一浏览器[登录寸进](https://inchward.com/login)，再打开[设置](https://inchward.com/settings)。如果正在体验演示，请用自己的账号登录。

若能看到工具却无法查询，请核对服务地址、令牌是否已撤销，以及认证栏是否重复填写了 `Bearer`。仅安装 Skill 不会自动连接账号。支持斜杠命令的助手也可以用 `/inchward` 选中技能。

</details>

<details>
<summary><strong>会改动哪些数据？在哪里查看用量？</strong></summary>

只想先看方案时，请直接说「只给建议，不要写入」。任务和备注可能由你选择的 AI 服务处理，请确认可以分享这些内容。停用连接时，可在「MCP 用量与令牌」中撤销令牌。参阅[寸进隐私政策](https://inchward.com/legal/privacy)。

成功调用按次计量，一句话可能需要多次调用。查询、写入和回查分别计次，本月已用和剩余额度都在「MCP 用量与令牌」中。

</details>

<details>
<summary><strong>能批量导入多个目标吗？断线后怎么办？</strong></summary>

常规和到期开始事项都要填写大于零的预估用时。到期开始还要选开始日期，到期结束要选完成日期。开启四象限后，每一项都要明确类别。助手会先列出缺少的信息，等你确认再录入。

同名任务请说明是沿用旧记录还是另开一期。原会话保留了本批次编号时，助手可以按编号回查。查不全、记录有变或无法区分同名项时，需要先核对。

目标和阶段已存在、你允许查询完整任务列表、账号任务加上新增后仍少于 200 项时，助手可以把不同目标中同一批能创建的任务合并提交。每批写入后统一回查，再创建依赖它们的任务。只允许查看指定目标时会分开处理。

</details>

<details>
<summary><strong>能创建目标、查关键路径或自动排期吗？</strong></summary>

取决于你连接的寸进 MCP 提供哪些工具。基础工具支持查询已有目标、管理阶段和任务、记录独立待办、计时及查询累计统计。没有创建目标的工具时，请先在[工作台](https://inchward.com/projects)建好目标。精确关键路径、区间去重工时和自动排期都需要对应工具。

排期预览不会保存。保存时系统会根据最新数据重新计算整个账号的排期，还可能处理到期事项。两次预览一致也无法锁定其他设备上的修改。开启全自动排期后，普通任务变动也可能改变日期。

</details>

<details>
<summary><strong>要安装 Python 吗？</strong></summary>

日常操作无需 Python。助手能运行 Python 3.10 或更高版本时，可以使用以下标准库脚本。它们只在本地处理传入的 JSON，不读取令牌、不联网，也不会直接修改账号。

- [规划计算](skills/inchward/references/decisions.md) · `plan.py` 核算时间预算、选择任务组合、查找阻塞和校准估时。
- [项目与依赖](skills/inchward/references/projects.md) · `prepare_tasks.py` 核对已有任务并生成分批创建参数。
- [计划与工时](skills/inchward/references/planning.md) · `compare_schedule.py` 比较两轮完整排期预览。

无法运行脚本时，助手仍可按文档核对数据，但复杂组合和大清单可能需要分开处理。自行调用旧版导入脚本的用户，升级后请补上实际查询参数 `query`，并用 `reuse` 或 `distinct` 明确同名任务的处理方式。

</details>

---

[寸进官网](https://inchward.com/) · [网页版](https://inchward.com/login) · [下载 App](https://inchward.com/download) · [Skill 文件](skills/inchward/SKILL.md)

<details>
<summary>提交规范</summary>

提交标题采用 `类型 说明` 格式。类型和中文说明之间用一个半角空格分隔，不加冒号。新增功能用 `feat`，例如 `feat 增强寸进任务导入与智能规划`。

</details>
