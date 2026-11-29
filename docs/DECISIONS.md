# Andy 架构决策 · 详细说明

> 这份文档写给"要拿它讲清楚设计"的人，也写给"想知道自己用起来会有什么差别"的人。
> 每个决定都按同一套结构讲：**场景 → 两种做法 → 实际代码怎么跑 → 关键函数 → 实例演练 → 差别与代价 → 什么时候该换**。
> 所有参数都能在 `config.py` 和对应函数里核对；文中出现的数字，标注了来源。

---

## 目录

- [0. 先约定几个词](#0-先约定几个词)
- [决策 0：命名与身份（Andy / Wen）](#决策-0命名与身份andy--wen)
- [决策 1：记忆检索用 embedding 语义，关键词留作降级](#决策-1记忆检索用-embedding-语义关键词留作降级)
- [决策 2：提醒用"每 30 秒看一眼表"，不是每条挂一个闹钟](#决策-2提醒用每-30-秒看一眼表不是每条挂一个闹钟)
- [决策 3：长期事实有两条路——规则抓 + 模型主动记](#决策-3长期事实有两条路规则抓--模型主动记)
- [决策 4：对话直接调接口，不用 LangChain](#决策-4对话直接调接口不用-langchain)
- [决策 5：这一期不做 HTTP；MCP 后来只接了 stdio](#决策-5这一期不做-httpmcp-后来只接了-stdio)
- [决策 6：单用户档案，先建档再谈多用户](#决策-6单用户档案先建档再谈多用户)
- [决策 7：模型"只报喜不落地"——先锁工具，再核对结果，最后丢历史重试](#决策-7模型只报喜不落地先锁工具再核对结果最后丢历史重试)
- [决策 8：外部能力用 stdio MCP 客户端，不把每个服务写进主代码](#决策-8外部能力用-stdio-mcp-客户端不把每个服务写进主代码)
- [决策 9：语音用 edge-tts 在线合成，Windows SAPI 兜底，语种与音色分开设置](#决策-9语音用-edge-tts-在线合成windows-sapi-兜底语种与音色分开设置)
- [决策 10：日期/星期/时间本地确定性回答，不交给模型](#决策-10日期星期时间本地确定性回答不交给模型)
- [决策 11：记忆按五类块存，改值留历史，知识按空间分块](#决策-11记忆按五类块存改值留历史知识按空间分块)
- [附录 A：参数总表](#附录-a参数总表)
- [附录 B：代码地图](#附录-b代码地图)
- [附录 C：怎么自己验证这些说法](#附录-c怎么自己验证这些说法)
- [附录 D：已知边界（还没做和做不精确的地方）](#附录-d已知边界还没做和做不精确的地方)

---

## 0. 先约定几个词

不然后面每句都要停下来解释。

| 词 | 用大白话说 | 在这个项目里具体指什么 |
|---|---|---|
| **token** | 模型计费和"能看多长"的最小单位。中文大约 1 个字 1 个 token，英文大约 4 个字符 1 个 token | 我们用它衡量"每轮塞给模型的记忆有多重"，上限 2500（估算，不精确） |
| **prompt** | 发给模型的一整段输入，包含人设、规则、历史、你这句话 | `prompts.SYSTEM_PROMPT` + 每轮动态内容 |
| **前缀（prompt prefix）** | 每次请求里**完全相同**的开头部分 | 人设 + 处理范式，每轮一字不变 |
| **KV Cache** | 模型服务端把"相同前缀"的计算结果缓存下来，下次不用重算 | 前缀越稳定，响应越快、越省；这是"稳定前缀前置"的原因 |
| **embedding（向量）** | 把一句话变成一串数字，意思相近的句子数字也相近 | 本版默认使用：embedding-3，2048 维，存 `event_vectors` |
| **语义检索** | 用 embedding 找"意思相近"的历史 | 本版默认路径（向量侧） |
| **字面/关键词检索** | 两段文字里出现了相同的字或词，就算相关 | 本版作为降级与补充（关键词侧） |
| **RRF** | 一种把"关键词检索结果"和"向量检索结果"合并排序的算法 | 本版已用：两路各按名次贡献 `1/(60+名次)` |
| **schema（工具说明书）** | 告诉模型"有哪些工具、每个工具要什么参数"的结构化描述 | `core/tools.py` 的 `TOOLS` 列表 |
| **function calling** | 模型不直接回答，而是输出"我要调用某工具 + 参数"，由程序执行 | `brain` 里的工具循环 |
| **幂等** | 同样的操作做多次，结果和做一次一样 | 建档、建表都是幂等的 |
| **append-only** | 只追加、不修改旧记录 | `chat_events` 表 |
| **WAL** | SQLite 的一种日志模式，读写并发更好 | `core/db.py` 初始化时开启 |
| **心跳（heartbeat）** | 后台每隔固定时间醒一次，检查有没有要做的事 | 调度器每 30 秒检查提醒表 |

---

## 决策 0：命名与身份（Andy / Wen）

### 场景
你打开程序，希望它叫你名字，并且它自己知道"我叫 Andy，我在服务 Wen"。

### 怎么做
- 助手名：`config.APP_NAME = "Andy"`，窗口标题、聊天署名、CLI 提示都读这个常量；人设提示词第一句是"你是 Andy"。
- 用户名：`core/profile.py::ensure_first_user()` 首次启动写入 4 个字段 + 1 条语义事实：

| 键 | 值 | 作用 |
|---|---|---|
| `user_name` | Wen | 称呼、画像归属 |
| `user_since` | 2026-11-25 | 建档日期 |
| `assistant_name` | Andy | 助手名（与配置同步） |
| `user_note` | 首位用户 | 备注 |
| 语义事实 `name=Wen` | domain=general | 每轮注入给模型，模型因此知道"你是 Wen" |

### 关键函数

| 项 | 内容 |
|---|---|
| 归属 | `core/profile.py` |
| 函数 | `ensure_first_user(name="Wen") -> {"created": bool, "name": str}` |
| 行为 | 已有 `user_name` 就只补齐 `assistant_name`；没有才写全套 |
| 用错后果 | 如果你手动清空 `user_profile` 再启动，会重新建档；如果你用 `--name` 改成一个新名字，**不会**覆盖已有档案（这是有意的，避免误改） |
| 查看 | `python scripts/init_user.py --show` |
| 改名 | `python scripts/init_user.py --name 新名字`（当前实现只对未建档生效；要强制改，需要我加参数） |

### 你会感觉到的差别
- 窗口左上角：`服务对象：Wen`；开场白：`Wen，我在。`
- 问"我是谁"，它会答 Wen；问"你叫什么"，它会答 Andy。

---

## 决策 1：记忆检索用 embedding 语义，关键词留作降级

### 一句话
**找历史先算"意思像不像"（embedding 向量），再和"字对不对得上"（关键词）两路排名融合；向量接口不可用才退回纯关键词，对话不会因此中断。**

### 场景（两个真实会遇到的）

**场景 A**：11 月 22 日你说过"下周三软考，帮我记一下"。11 月 25 日你问"我下周有什么事？"
- 关键词：有"下周"字样，能召回。
- 向量：也能召回，还能把"软考"和"证/考试"放在相近位置。
- 两路都命中时，RRF 会给同一条更高的分。

**场景 B**：你说过"周三要交软件设计师的证"，今天问"我那个证的事怎么样了？"
- 关键词：这句话 9 个字里只有"证""的"两个字对得上 → 2/9≈0.22 < 0.35，**召回不到**。
- 向量：实测余弦中心化后 0.11，能排到第一（详见下面的实测表）。

所以这次不是"先用简单的"，而是**直接把语义检索做成默认路径**，关键词只做降级和补充。

### 上一版（已废弃）：字符重合度打分

做法：把你这句话切成单字集合，历史也切一遍，分数 = 交集 ÷ 你这句话的字数，≥0.35 才算。

废弃原因：场景 B 直接失效（0.22 被阈值丢掉）；而"今天""了""的"这种常见字又会把无关内容抬到 0.4 以上。这两个毛病是同一个原因——**字面重合不等于意思相关**。

### 现在怎么做：写入、查询两条路径

**写入路径（不阻塞对话）**

1. 你说一句话 → 先落 `chat_events`，本轮对话照常进行；
2. `brain` 每轮触发一次 `memory.kick_backfill()`，起一个后台守护线程；
3. 线程按 id **从旧到新**找"还没有向量"的事件，每批 16 条，调 embedding-3；
4. 拿到 2048 维向量 → 归一化成单位向量 → float32 存 `event_vectors`（`BLOB`）；
5. 每轮最多补 400 条（`EMBED_BACKFILL_MAX`），补不完下次继续；失败立刻停，不刷接口。

为什么不在写入时同步算：每条多一次网络往返，几句闲聊就会明显卡顿；后台补索引的代价只是"刚说的话暂时没有向量"，而刚说的话本来就在最近 12 条原文里，不靠向量召回。

**查询路径（每轮一次，约一次 embedding 调用）**

1. 取最近 1000 条向量，算这批向量的均值 `mean`；
2. 你这句话 → embedding-3 → 单位向量 `q`；
3. **中心化**：`q - mean` 再归一化；每条历史向量也减 `mean` 再归一化；
4. 用点积算相似度（等价于中心化余弦），按分数降序；
5. 排除最近 12 条（它们会原样进 prompt，重复注入浪费预算）；
6. 只保留 `≥ max(0.10, 最高分 - 0.06)` 的，最多 10 条（`EMBED_MIN_SCORE`、`EMBED_MARGIN`）；
7. 关键词侧照旧算一遍（阈值 0.35，最多 10 条）；
8. **RRF 融合**：每路按名次贡献 `1/(60+名次)`，同一个事件两路都出现就累加，取前 3；
9. 拼成 `- (日期) 内容前 80 字` 注入"可能相关的往事"。

**降级顺序**：查询向量失败（网络/额度）→ 只用关键词；库里还没有向量 → 只用关键词；两路都空 → 不注入。任何一步失败都不会让这一轮对话报错。

### 关键函数

| 函数 | 归属 | 参数 | 返回 | 用错后果 |
|---|---|---|---|---|
| `embed_texts(texts, model=None)` | `core/embedding.py` | 一批文本 | `list[np.ndarray]` 或 `None` | 一次传太多条可能超接口限制；失败返回 `None`，调用方不判空就会写进零向量 |
| `embed_query(text)` | 同上 | 一句话 | 单位向量或 `None` | 进程内缓存 64 条；改模型参数后旧缓存不会自动失效，重启即可 |
| `_store_vector(event_id, content)` | `core/memory.py` | 事件 id、原文 | `bool` | 原文为空会白算一次；写入用 `INSERT OR REPLACE`，重复不会产生两条 |
| `backfill_vectors(batch=16, limit=400)` | 同上 | 每批条数、本次上限 | `{"embedded","failed","remaining"}` | `limit` 设太大 → 后台线程长时间占接口；失败立刻停，不会无限重试 |
| `kick_backfill(limit)` | 同上 | 本次上限 | `bool`（是否新起线程） | 重复调用不会起第二个线程；线程是 daemon，关程序即结束，下次启动继续补 |
| `search_events(query_text, top_k=3, mode="auto", threshold=0.35, exclude_recent=12)` | 同上 | 问句、条数、模式（auto/keyword/vector）、关键词阈值、排除最近条数 | `list[dict]`（含 `score/via/vector_score/keyword_score`） | `top_k` 调大 → 噪声挤预算；`exclude_recent=0` → 最近对话被重复注入；`mode="keyword"` 只用于排查，不是默认 |
| `_load_vectors(model, limit=1000)` | 同上（内部） | 模型名、最多加载条数 | `(ids, 中心化矩阵, 均值)` | 缓存按"条数+最大 id"失效；若原地改写向量不增删，缓存不会刷新 |

### 实例演练（实测数据，不是示意）

用 8 条合成历史（只有用户发言，避免助手回声干扰），真实调用 embedding-3：

| 问句 | 关键词 top1 | 向量 top1 | 混合第一 |
|---|---|---|---|
| 那个证的事怎么样了 | 无 | 周三要交软件设计师的证…（0.11） | 证句（vector） |
| 我下周有什么要交的 | 下周要交课程设计文档（0.44） | 同一条（0.24） | 同一条（both） |
| 中午吃饭要注意什么 | 无 | 妈妈说周末回家吃饭（0.23） | 吃饭句；**第二条是"我对花生过敏"（0.19）** |
| 今天状态怎么样 | 无 | 今天好累，不想动（0.37） | 好累句（vector） |

两个要点：

1. 0.11、0.37 这类数字**只用于排序和过阈值**，不是"11% 像"。绝对大小取决于语料和模型，不要拿去和别的系统比。
2. "中午吃饭"的第一名是"回家吃饭"而不是"花生过敏"，但过敏那条排在第二，会一起进上下文——最终由模型判断该提醒你避开花生。检索负责"别漏"，判断负责"说准"。

### 为什么必须"减均值"（这一步不做，整个方案会失效）

embedding-3 的中文向量有一个很强的公共方向，任意两句话直接算余弦都在 0.5 上下，相关与无关分不开。实测三组：

| 问句 | 对比句 | 直接余弦 | 减均值后 |
|---|---|---|---|
| 那个证的事怎么样了 | 周三要交软件设计师的证 | 0.641 | 0.108 |
| 同上 | 我把软考冲刺记到学习里了 | 0.625 | 0.102 |
| 同上 | 今天好累，不想动（无关） | 0.512 | 0.005 |

减法之后，无关句掉到 0 附近，相关句还留在 0.10 以上，阈值才立得住。代价是**均值的估计依赖语料规模**：只有几条历史时均值很粗，历史多了会更稳，但分布也会变，所以阈值需要复核（见下一节）。

### 弱点与代价（如实列出）

1. **依赖网络和额度**：接口挂了就降级到关键词，场景 B 那种换说法又会漏。
2. **阈值是在小语料上标的**：0.10 来自 8~16 条合成数据，不是通用常数；正式库积累到几百条后应当复核。
3. **同题挤占**：前 3 条可能全是软考相关，没有做多样性去重（MMR 之类）。
4. **不看时间与重要性**：三个月前和昨天的权重一样；`importance` 字段还没参与打分。
5. **补索引有延迟**：老事件要等后台线程跑完才有向量；补之前只能靠关键词。
6. **有调用成本**：每条事件一次向量化（批量 16 条一次请求），每轮查询一次（同一句话有缓存）；具体单价以服务商计费为准。
7. **向量和原文绑定**：事件是被追加的、不改写，所以目前不需要"改一条重算一条"的逻辑；以后若支持编辑历史，必须补。

### 你会感觉到的差别

| 现在能做 | 现在仍做不好 |
|---|---|
| 换说法召回（"证的事""要交什么"） | 跨多轮的指代（"那个"指什么，仍靠最近 12 条原文让模型自己判断） |
| 概括式、口语化提问 | 精确按某个词查全部记录（可临时用 `mode="keyword"`） |
| 向量挂了照常对话（退回关键词） | 完全不联网的记忆检索 |

### 什么时候该调、该换

- **事件超过 2000 条，或你实测开始漏**：先跑 `python scripts/check_retrieval.py`，把漏的问句加进去，看分数再决定调 `EMBED_MIN_SCORE`，不要凭感觉改。
- **同题挤占明显**：在 `_rrf_merge` 之后加"同一话题最多 2 条"或 MMR 去重。
- **要更准**：加 rerank——先取 10 条，再用小模型或规则重排，而不是继续调阈值。
- **不建议现在上向量库**：1000×2048 的矩阵在本地点积是毫秒级，FAISS/Chroma 只会增加部署和运维成本；等单机内存真的放不下再说。

对话层、工具层、窗口层都不用改，因为大家只依赖 `search_events()` 的返回结构。

---

## 决策 2：提醒用"每 30 秒看一眼表"，不是每条挂一个闹钟

### 一句话
**提醒的"唯一真相"只存在数据库一张表里；后台每 30 秒看一眼，到点就响。**

### 决定（2026-11-26）
**保持心跳方案，不改成“每条挂一个闹钟”。** Wen 授权 Andy 决定。理由：单表不会出现两套状态，重启/补发逻辑已经被测试覆盖，当前提醒量（几十条）下开销可以忽略。已知代价（程序关着不响、误差 ≤30 秒）作为当前版本边界接受；将来要关机提醒，加 Windows 计划任务是独立增量，不影响这套结构。

### 场景（三个真实会遇到的）

**场景 A**：你设了"每天 19:30 提醒弟弟写作业"，19:00 关掉程序，20:00 再打开。
- 如果"闹钟"只存在内存里：关掉就没了，第二天也不会响，但界面上还显示"已设置"——最坏的一种错。
- 如果"闹钟"和数据库各存一份：重启后可能恢复两个闹钟，同一条提醒响两次。

**场景 B**：你设了"11 月 28 日 09:00 提醒我交材料"，28 日 08:50 打开程序。
- 心跳方案：09:00 后的第一次检查（最多 30 秒内）触发。

**场景 C**：你 28 日 10:30 才打开程序，提醒已经过了 1.5 小时。
- 心跳方案：启动时做一次"补发"，把错过的合并成一条通知，不逐条刷屏。

### 做法 A（最初想做的）：每条提醒注册一个定时任务

逐步流程：

1. 建提醒时，除了写数据库，还向调度器注册一个 job（到点执行）；
2. 到点，job 执行，弹提醒；
3. 程序重启，从数据库把 job 一条条恢复。

问题在两处：

- **两套状态**：数据库说"已启用，下次 19:30"，内存 job 说"我这儿没有"。谁对？很难判断，最后往往靠"启动时全部重建"擦屁股，但重建期间可能重复触发。
- **恢复逻辑复杂**：一次性、每日、每周、已停用、已过期，要分别处理；漏一种就出事故。

### 做法 B（实际做的）：心跳 + 单表

逐步流程（对应 `core/scheduler.py`）：

**建提醒时**（`create_reminder`）：
1. 校验规则格式（`parse_expr`）；
2. 算下一次触发时间（`compute_next`）；
3. 写一行 `reminders`：内容、规则类型、规则表达式、`next_fire_at`、`enabled=1`。

**心跳时**（`Scheduler._tick`，每 30 秒）：
1. 查 `enabled=1 AND next_fire_at <= 现在` 的提醒；
2. 对每一条：**先**算出下一次时间并写回表（`_advance`），**再**触发回调；
3. 回调把内容交给窗口 → 右下角浮层 + 写进对话流。

**启动时**（`Scheduler._catch_up`）：
1. 查所有 `next_fire_at` 已过的提醒；
2. 如果迟到超过 10 分钟（`MISS_GRACE_MINUTES`）：`missed_count` 加对应天数，并把内容收进"错过清单"；
3. 无论迟到多久，都把下一次时间推到未来（一次性提醒则停用）；
4. 如果有错过清单，合并成一条 `type=catch_up` 的通知。

**为什么"先推进时间再触发"**：如果触发时程序崩了，至少下次时间已经写好，不会造成"同一条每 30 秒重复弹"的死循环。代价是极端情况下可能漏一次，但不会刷屏。

### 关键函数

| 函数 | 归属 | 参数 | 返回 | 用错后果 |
|---|---|---|---|---|
| `parse_expr(rule_type, rule_expr)` | `core/scheduler.py` | `rule_type`: once/daily/weekly；`rule_expr`: 时间表达式 | `(True, None)` 或 `(False, 错误信息)` | 不校验就入库 → 心跳算不出下一次，提醒永远不响 |
| `compute_next(rule_type, rule_expr, after=None)` | 同上 | `after` 默认现在 | `datetime` 或 `None`（一次性且已过期） | 传入过去时间当 `after` → 每日提醒也会算到过去 |
| `create_reminder(content, rule_type, rule_expr, task_id=None)` | 同上 | 内容、规则、可选关联任务 | `{"ok","id","next_fire_at","text"}` 或 `{"ok": False,"error"}` | 内容为空/时间已过 → 返回失败，不会半写 |
| `Scheduler.start(catch_up=True)` | 同上（类方法） | 是否启动补发 | 无 | 重复 `start` 会重复起心跳（内部有 `started` 保护） |
| `Scheduler._tick()` | 同上（内部） | 无 | 无 | 不拿锁并发跑 → 同一条可能被两个线程同时推进 |
| `Scheduler._catch_up()` | 同上（内部） | 无 | 无 | 不补发 → 关程序期间错过的提醒永远消失 |
| `Scheduler.fire_now(id)` | 同上 | 提醒 id | 无 | 只用于界面"测试"，**不会**改 `next_fire_at`，所以不会影响真实排期 |

### 实例演练

**建提醒**：11 月 25 日 10:00，设"每天 19:30 提醒弟弟写作业"。
- `compute_next("daily","19:30")` → 今天 19:30；
- 表里：`next_fire_at=2026-11-25 19:30:00`，`enabled=1`。

**第一次触发**：19:30:00 之后的第一次心跳（假设 19:30:18）。
- 查到到期 → `_advance` 算出明天 19:30 → 写回 → 回调弹窗 → 对话流出现"⏰ 提醒 弟弟写作业"。

**关程序再开**：19:00 关，20:00 开。
- `_catch_up` 查到 `next_fire_at=19:30`，迟到 30 分钟 > 10 分钟 → `missed_count += 1` → 推进到明天 19:30 → 发一条"启动时发现错过的提醒：弟弟写作业"。

**迟到 5 分钟**（19:35 打开）：
- 迟到 ≤ 10 分钟 → 不记 `missed_count`，但会推进到明天并**补发一次**，文案里标"刚到点：弟弟写作业"。
- 提示：补发只发一条汇总，不会按错过次数逐条刷屏。

### 你会感觉到的差别

| 有 | 没有 |
|---|---|
| 关程序期间不响；重开时补一条汇总（含"错过"和"刚到点"两类） | 关机状态下的提醒（需要 Windows 计划任务） |
| 到点误差 ≤ 30 秒 | 秒级精度 |
| 不会重复弹两次 | 单次补发只覆盖启动那一刻，之后的新提醒仍靠心跳 |

### 代价
- 后台每 30 秒醒一次（很轻，但确实不是零）；
- 一次最多检查几十条提醒，量大时要看查询效率（有 `next_fire_at, enabled` 索引）。

### 什么时候该换，换哪里
- **要关机也提醒**：写一个 Windows 计划任务，开机自启程序；或在系统层做通知（不属于本项目的 Python 代码）。
- **要秒级精度**：`TICK_SECONDS` 从 30 改到 5；注意唤醒次数变 6 倍。
- **要调整补发口径**：现在迟到 ≤10 分钟标“刚到点”补发、超过 10 分钟记 `missed_count` 进“错过”；改 `MISS_GRACE_MINUTES` 即可移动这条分界线。

---

## 决策 3：长期事实有两条路——规则抓 + 模型主动记

### 一句话
**"我叫 Wen"这种明确的事实，模型会主动调工具记；"我过敏"这种关键词明显的，规则兜底自动抓。两条路都写进同一张表，并去重。**

### 场景

**场景 A**：你说"我叫 Wen，以后叫我 Wen 就行。"
- 规则命中"我叫" → 抓"Wen"；
- 模型也可能同时调 `memory_save`；
- 两条路都写 → 必须去重，否则画像里两条"名字"。

**场景 B**：你说"我对花生过敏，别推荐带花生的。"
- 规则命中"过敏" → 抓"花生"（取关键词后的第一段）；
- 下次你说"中午吃什么"，它应该能想到"避开花生"。

**场景 C**：你说"最近压力好大，什么都不想干。"
- 规则不命中任何长期事实 → 不写画像（正确：情绪不是长期事实）。

**场景 D**：你说"我每周二晚上固定打球。"
- 规则表里没有这条 → 规则漏；
- 模型如果判断这是长期习惯，会调 `memory_save` 记下来（这是模型主动路径的价值）。

### 两条路分别怎么跑

**路 1：规则自动抽（被动）**

`memory.extract_facts(text)` 在每轮用户输入后调用，规则表 `FACT_RULES` 共 8 条：

| predicate（事实类型） | domain | 触发关键词 | 抓什么 |
|---|---|---|---|
| `name` | general | 我叫 / 我的名字是 / 叫我 | 关键词之后、第一个标点之前的内容 |
| `allergy` | life | 过敏 | 同上 |
| `chronic` | life | 慢性病 / 老毛病 | 同上 |
| `exam_anchor` | study | 考试 / 答辩 / 面试 | 同上 |
| `work_anchor` | work | 截止 / deadline / 交付 / 汇报 | 同上 |
| `preference` | general | 我不喜欢 / 我喜欢 / 别对我 / 不要对我 | 同上 |
| `habit_study` | study | 每天…学 / 固定…复习 | 同上 |
| `habit_life` | life | 每天…睡 / 作息 | 同上 |

抓取规则有一个硬边界：**只取关键词后面、第一个标点之前的那段，长度 1~60 字**。所以：
- "我叫 Wen，晚上十点后别提醒我" → 抓"Wen"（到逗号停）；
- "我下周有考试，但还没复习" → 关键词"考试"后面紧跟逗号 → 抓到空串 → **不记**（这是漏抽，见附录 D）；
- "我对花生过敏" → 抓"花生"。

**路 2：模型主动记（主动）**

模型看到工具说明书里有 `memory_save(predicate, object, domain)`，在它判断"这是长期有效信息"时调用。人设提示词里写了两条约束：
- 只记长期有效的事实（称呼、习惯、偏好、长期安排、身体状况）；
- 一次性闲聊、当天情绪，不写长期记忆。

### 去重规则（两条路汇合的地方）

`memory.upsert_fact(predicate, obj, domain, confidence, source_event_id)`：

1. 精确相同 → 只更新 `updated_at`；
2. 文本相似度 > 0.9 → 合并（用新文本覆盖）；
3. 一个是另一个的子串，且长度差 ≤ 6 → 合并（比如"Wen"和"Wen 同学"）；
4. 都不满足 → 新增一条。

**用错后果**：如果去掉去重，你说五次"我叫 Wen"，画像里就有五条名字，每轮注入五遍，既浪费 token，也会让模型以为你有多个名字。

### 关键函数

| 函数 | 归属 | 参数 | 返回 | 用错后果 |
|---|---|---|---|---|
| `extract_facts(text, source_event_id=None)` | `core/memory.py` | 用户原话、可选来源事件 id | 写入结果列表（可能为空） | 对整段长文调用 → 只抓第一个标点前的内容；对每句都调 → 重复写入（靠去重兜住） |
| `upsert_fact(predicate, obj, domain="general", confidence=0.8, source_event_id=None)` | 同上 | 事实类型、内容、领域、置信度、来源 | `{"ok","action","id","fact"}` | `predicate` 乱写（如"info"）→ 画像无法按类型检索；`obj` 超过 60 字 → 注入时过长 |
| `get_facts(domain=None, limit=20)` | 同上 | 领域、条数 | `list[dict]` | `limit` 太大 → 每轮注入过长，被预算裁掉，等于没注入 |

### 实例演练（同一个名字，两条路都写）

- 规则先抓到 `name=Wen`，写入 id=1；
- 模型随后调 `memory_save(predicate="name", object="Wen")`；
- `upsert_fact` 命中"精确相同" → 只更新 `updated_at`，表里仍然只有 1 条；
- 下一轮注入 `【关于用户】- name: Wen`。

### 你会感觉到的差别

| 会记住 | 不会记住 |
|---|---|
| 名字、过敏、慢性病、明确说的偏好 | 当天情绪、随口一句"好累" |
| "每天 7 点背单词"这类关键词明显的习惯 | 规则表没覆盖、模型也没主动记的习惯（比如"每周二打球"） |

### 代价
- 规则会漏（关键词后接标点就抓不到）；
- 模型主动记会"多记"或"记错"，所以需要去重和人工可删（目前删除入口还没做，见附录 D）。

### 什么时候该换，换哪里
- **加规则**：`FACT_RULES` 加一行，几分钟；
- **提高抽取质量**：对话结束后异步调一次模型抽取（不阻塞当轮），写到同一个 `upsert_fact`；
- **给用户删除入口**：在窗口加"画像"页，列出 `semantic_facts`，支持删除。

---

## 决策 4：对话直接调接口，不用 LangChain

### 一句话
**每次对话就是"发一次流式请求 → 模型说要调工具就执行 → 把结果塞回去再问一次"，这个循环自己写，最多 4 轮。**

### 决定（2026-11-26）
**保持直连 SDK + 自写工具循环，不上 LangChain。** Wen 授权 Andy 决定。理由：当前是单模型、单用户、工具数量个位数，直连能精确插入时间拦截、假报喜核对、丢历史重试这些保障；框架会把这些关键控制点藏进抽象层。已知代价（最多 4 轮、无多智能体编排）当前任务形态用不到。触发升级的条件：出现跨 5 步以上的复杂任务、需要多模型分工或可观测链路时，再评估编排层。

### 场景

**场景 A**：你问"今天还有什么要紧的？"
希望：字一个个冒出来，而不是等 3 秒整段出现；模型自己决定去查任务，而不是你手动点按钮。

**场景 B**：你问"模电实验报告我做完了"。
希望：它先找到那条任务、改成完成，再回复你"已标记完成"，而不是嘴上说"好的"但数据库没动。

**场景 C**：模型给了个不存在的任务编号 123456。
希望：工具返回"没找到"，它换一种方式（按标题找）或老实说找不到，而不是整个对话报错。

### 做法 A（V1 用的）：LangChain

`ChatOpenAI` + LCEL 链 + 框架的工具循环。好处是"标准"，坏处是：
- 流式和工具调用的增量拼接由框架处理，出问题时你看到的是框架的抽象错误；
- 版本升级可能改变行为（同一个写法，两个版本表现不同）；
- 想在中途插入"时间硬拦截""把工具失败变成一句人话"，要改框架回调，不直观。

### 做法 B（现在用的）：openai SDK + 自己写的循环

逐步流程（对应 `brain.ask_baymax()`）：

1. **时间硬拦截**（调模型之前）：如果句子里有“提醒我/叫我/别忘了/定时”，但没有任何**钟点**（HH:MM、X点、中文数字点、半小时、一刻、整点），直接反问“几点提醒你？”，**不调模型**。只给“明天/下周”也算没给时间，避免模型自己编 09:00。
2. **取历史**：从 `chat_events` 取最近 12 条（`HISTORY_LIMIT * 2`），此时**还没写本轮输入**，避免重复。
3. **组装上下文**：`memory.build_context()` 产出"事实 / 今日状态 / 召回"三段，按优先级裁剪到 2500 token 以内。
4. **拼消息**，顺序固定：
   ```
   [system] 人设 + 处理范式（恒定，一字不变）
   [system] 当前时间 + 动态上下文（每轮变）
   [user/assistant...] 最近 12 条原文
   [user] 你这句话
   ```
   **为什么这个顺序**：恒定部分放最前，服务端能缓存前缀；动态部分靠后，不破坏缓存。
5. **第一次流式请求**：带着 `tools` 说明书和 `tool_choice="auto"`；边收边把文字通过回调吐给窗口，同时把工具名和参数碎片拼起来。
6. 如果**没有**工具调用 → 这段文字就是回答，结束。
7. 如果**有**工具调用：
   - 把模型这轮的"我要调工具"记成一条 assistant 消息；
   - 逐个执行 `tools.call_tool(name, args)`；
   - 每个结果作为一条 `tool` 消息塞回对话；
   - 回到第 5 步，最多 `MAX_TOOL_ROUNDS = 4` 轮。
7.1 **假报喜拦截**：本轮明确要求写入（建任务/更新/记事实/设提醒），回复却出现“已设置/已记下/我会每天叫你”这类说法，而本轮没有任何成功的写工具 → 丢掉多轮历史、只带当前这句重试；提醒意图锁了工具却零调用也直接重试。重试仍不调工具，就如实说“没写进系统”，不再骗用户。
8. **落库**：用户这句话、最终回答各写一条 `chat_events`。
9. **返回并广播事件**：`{"reply","tools_called","tool_results","context_meta","context_preview","error","cancelled"}`；若传了 `on_event`，同时发出 `text_delta/tool_start/tool_result/approval_request/done/error`。桌面与 CLI 只消费事件，不各自解析返回值。

### 关键函数

| 函数 | 归属 | 参数 | 返回 | 用错后果 |
|---|---|---|---|---|
| `ask_baymax(user_input, on_chunk=None, session_id="default", on_event=None, should_stop=None)` | `core/brain.py` | 用户输入、旧流式回调、会话 id、事件回调、停止判断 | 上述 dict | `on_event` 里做耗时操作 → 卡住流；`should_stop` 永远返回 True → 每轮都取消；`session_id` 乱传 → 历史分裂 |
| `needs_time_clarify(text)` | 同上 | 一句话 | `bool` | 关键词表加太宽（比如把"记得"也加进去）→ 正常对话被拦截反问 |
| `_stream_once(messages, on_chunk=None, tool_choice="auto", on_event=None, emit_delta=True, should_stop=None)` | 同上（内部） | 完整消息列表、回调、工具选择策略、事件回调、是否发文字增量、停止判断 | `(文本, [{"id","name","arguments"}])` | 不加 `tools` 参数 → 模型永远不会调工具，只会嘴上说；把 `tool_choice` 当绝对保证 → 服务端可能不执行，仍要靠“假报喜拦截”兜底 |
| `tools.call_tool(name, args)` | `core/tools.py` | 工具名、参数字典 | 统一 dict；失败也是 dict | 直接 `raise` → 一次工具失败打断整轮；不校验名字 → 未知工具 |
| `tasks.find_by_title(title, limit=5)` | `core/tasks.py` | 标题关键词 | 未完成任务的列表 | 匹配阈值太低 → 改错任务；当前有"精确 → 包含 → 相似度 0.45"三级，宁可返回多个让你确认，也不静默改错 |

### 实例演练（场景 B 的实际日志）

```
[tool] task_update {'title': '模电实验报告', 'status': 'done'} -> True
reply: 好的，模电实验报告已经标记为完成了。
```

- 模型没有编造 id，而是传了 `title`；
- `_tool_task_update` 用 `find_by_title` 找到唯一一条 → 用它的 id 更新；
- 如果找到两条（比如"模电实验报告"和"模电实验报告（补交）"），会返回 `ok=false` + `candidates`，让模型问你选哪个。

### 这个设计里两处需要如实说明

1. **工具调用的第一轮，模型如果先吐了文字**，用户会先看到这句，随后才看到第二轮正式回答。当前用的 `glm-4-flash` 在测试里基本不产生这种"前置文字"，但换模型后可能出现。
2. **4 轮上限**是防死循环，不是能力上限。超过 4 轮还在调工具，会回一句"我先按你说的办了几步，剩下的下一句继续"。复杂任务可能被截断，属于已知取舍。

### 你会感觉到的差别

| 有 | 没有 |
|---|---|
| 流式输出、工具真实执行、工具失败不崩 | 多步复杂任务的无限工具循环 |
| 模型名只改 `.env` 一行 | 多模型并行、链式编排（要自己加） |

### 什么时候该换，换哪里
- **换模型**：改 `ZHIPU_CHAT_MODEL`；如果新模型对 `tools` 支持不好，`_stream_once` 里要加降级（先纯文本回答）。
- **要更多轮**：`MAX_TOOL_ROUNDS` 调到 6，但要配"每轮耗时上限"，否则一次对话可能拖很久。
- **要流式工具参数更稳**：给 `_stream_once` 加"参数 JSON 校验失败就重试一次"。

---

## 决策 5：这一期不做 HTTP；MCP 后来只接了 stdio

> 2026-11-26 更新：MCP 已按**决策 8** 实现 stdio 客户端；远程 HTTP/SSE 与 FastAPI 仍未做。本节保留当时的取舍，避免"文档说没接、代码已经接了"。

### 一句话
**现在窗口直接调本地函数；外部能力走 stdio MCP；HTTP 服务仍未接。工具说明书和对话逻辑不动。**

### 场景

**场景 A（现在）**：你双击启动，不用先开任何后端服务。说"记一条任务"，窗口直接写本地 SQLite。

**场景 B（以后）**：你希望手机也能看同一份任务。这时任务数据必须放在一个服务里，桌面端只是客户端。

**场景 C（以后）**：你希望别的程序（比如另一个 Agent）也能用 Andy 的"建任务"能力。这时才需要 MCP。

### 最初想怎么做
一上来就 FastAPI + MCP：桌面端只当客户端，所有能力走 HTTP。

### 最后怎么做：把"说明书"和"执行"分开

`core/tools.py` 里有两样东西：

1. `TOOLS`：给模型看的 schema（工具名、描述、参数类型、哪些必填）；
2. `TOOL_REGISTRY`：给程序用的映射（工具名 → 真正的 Python 函数）。

`brain` 只认识这两样，不认识"函数是本地还是远程"。所以：

- 现在：`_tool_task_create` 里直接 `tasks.create_task(...)`；
- 接 FastAPI 后：`_tool_task_create` 里改成 `requests.post("http://127.0.0.1:8000/tasks", json=...)`，schema 不动；
- 接 MCP 后：改成调用 MCP client 的 `call_tool("task_create", args)`，schema 不动。

### 为什么现在不做

| 现在做 HTTP | 现在的实际情况 |
|---|---|
| 多一个进程要启动、要监督 | 双击就能用 |
| 多一类故障：端口占用、服务没起、序列化错 | 故障只在本地函数里 |
| 要定义接口契约（路径、鉴权、错误码） | 接口契约还没稳定（工具清单还在长） |
| 收益：多设备共享 | 现在只有一个用户、一台电脑 |

### 你会感觉到的差别
- 现在：启动快，断网也能记任务、看板、提醒（只有对话需要网络）。
- 以后：仍然双击启动；只是部分工具变远程，失败时 Andy 会说"服务没连上"，窗口不会打不开。

### 什么时候该换，换哪里
1. 先定接口契约：你的 FastAPI 项目暴露哪些路径、用什么鉴权、错误格式；
2. 写一层 `core/remote.py`，把 `TOOL_REGISTRY` 里的函数替换成 HTTP 调用；
3. 保留本地实现作为降级（服务连不上时退回本地）；
4. 之后再考虑 MCP：把同一批能力包成 MCP server，桌面端换成 MCP client。

---

## 决策 6：单用户档案，先建档再谈多用户

### 一句话
**这一版就是给 Wen 一个人用的；但表结构里已经留了"用户"的位置，以后加第二个用户不用重写记忆层。**

### 场景

**场景 A（现在）**：只有你一个人用，所有任务、提醒、对话都属于你。名字影响称呼和"这是谁的画像"。

**场景 B（以后）**：你想让家人也用，或者手机上也要有自己的一份。这时需要"每个用户一套数据"。

### 最后怎么做

`user_profile` 存 4 个键（见决策 0）；`semantic_facts` 有 `subject` 字段（当前固定 `'user'`）；`chat_events` 有 `session_id`（当前固定 `'default'`）。

也就是说：
- **现在**：单租户，所有数据一套；
- **结构上**：已经能区分"哪个用户/哪个会话"，只是还没用起来。

### 为什么不上账号体系
- 现在上登录、权限、迁移，收益为零，复杂度提前压到 MVP；
- 但字段先留好，以后加第二个用户只需要：`subject` 从固定值改成变量、`session_id` 按用户生成、窗口加一个切换入口。

### 你会感觉到的差别
- 现在：打开就是你，不用登录；换电脑要手动拷 `data/baymax.db`。
- 现在**没有**：多用户隔离、云同步、权限控制。

### 什么时候该换
- 需要第二个人用 → 先做"用户切换 + 数据隔离"；
- 需要多设备 → 先做 HTTP 服务（决策 5），再谈账号。

---

## 决策 7：模型"只报喜不落地"——先锁工具，再核对结果，最后丢历史重试

**场景**：连续聊了五六轮后，用户说"明天下午两点提醒我交实验报告"。`glm-4-flash` 回了"已设置提醒"，但 `reminders` 表是空的；又说"答辩稿那项我做完了"，回了"已标记完成"，任务其实还是待办。用户不会去查库，只会以为事情办好了。

这不是提示词没写清楚——规则里已经写了"没有调用就不能说已经办好"。问题在于多轮历史会把模型带偏，`tool_choice` 也不保证被服务端强制执行。

**两种做法**：

1. **继续加提示词、加 fewshot**：零成本，但本质是把规则再说一遍，模型该不调还是不调，无法验证。
2. **在代码里做结果核对**（本轮选择）：先按意图锁定工具，再看回复和真实写操作是否一致，不一致就换干净的上下文重试，仍不行就如实告知。

**具体三层**（`core/brain.py`）：

| 层 | 做什么 | 关键函数 |
|---|---|---|
| 第一层：意图锁定 | 提醒/更新/查询进展等意图明确时，首轮用 `tool_choice={"type":"function","function":{"name":...}}`；建任务不锁，交回模型排 due/domain | `force_tool_for` / `_stream_once` |
| 第二层：结果核对 | 只有本轮确实要求写入时，才检查回复是否含"已设置/已记下/已标记"；同时要求本轮有成功写工具，或规则抽取真的写入了事实 | `claims_done` / `_has_write_success` / `fact_written` |
| 第三层：丢历史重试 | 不一致时，丢掉多轮历史，只保留稳定前缀 + 当前时间/上下文 + 当前这句话，重试最多 2 轮；仍不一致就回"刚才只是嘴上说办好了，实际没写进系统，你再说一次" | `ask_baymax` 4.1 节 |

**为什么不是"直接自己解析参数、绕过模型"**：提醒/任务的自然语言表达太散（"下下周的周五""答辩稿那项"），自己写解析器会引入另一套错误；模型在**单句、无历史**时调工具是可靠的，所以只换上下文，不换执行者。

**代价与边界**：

- 多一次模型调用（仅在不一致时）；写入类回复不再流式输出，等落库后再显示，避免"先报喜后打脸"。
- 重试仍失败时用户会看到如实提示，这是有意为之——宁可承认没办，也不假装办好。
- 查询类回复（"您设置了一个提醒…"）不触发拦截；早期版本曾误伤，已修为"仅本轮要求写入才检查"。
- 建任务强制工具会打乱模型排 due/domain，已回退为不强制。

**验证**：`tests/test_regressions.py` 的 `test_fake_claim_is_caught_and_retried`、`test_fake_claim_without_tool_is_not_believed`；`scripts/chat_flow.py` 11 轮流程第 6 轮真实落库；`scripts/task_eval.py` 19/19。

---

## 决策 8：外部能力用 stdio MCP 客户端，不把每个服务写进主代码

### 场景
你想让 Andy 查日历、搜本地文件、开浏览器。按第一版的工具注册表，每接一个能力都要改 `core/tools.py`、重启程序；接五个就是五段互不相干的代码，权限也各写各的。

### 两种做法
- **做法 A：全部写成内置工具。** 简单、可控，但核心仓库会越来越胖，第三方服务更新一次就要改一次代码。
- **做法 B：MCP 客户端。** Andy 启动时读配置，连上外部 server，自动发现对方有哪些工具，再转成模型能看懂的 schema。加服务只改配置。

### 决定（2026-11-26）
**用做法 B，先实现 stdio 传输的 MCP 客户端，不引入第三方 `mcp` SDK。** 理由：协议本身不复杂（JSON-RPC 2.0 + 换行分隔），自己写能精确控制超时、权限、错误隔离，也少一层依赖。远程 HTTP/SSE 这一期不做。

### 流程（从启动到调用）
1. `main.py` 调 `mcp_client.start_all()`，读 `mcp_servers.json`；文件不存在就只记一条日志，内置工具照常用。
2. 每个启用的 server 起一个子进程：`command + args`，工作目录 `cwd`，环境变量合并 `env`。
3. 发 `initialize`（协议版本、clientInfo），收到结果后发 `notifications/initialized`。
4. 调 `tools/list`，支持 `nextCursor` 翻页；每个工具取 `name / description / inputSchema / annotations`。
5. 适配成 `mcp__<server>__<tool>`：名字只留字母数字下划线横线，避免和内置工具重名；描述加 `[MCP:server]` 前缀。
6. 模型选中后，`tools.call_tool()` 按前缀路由；`MCPManager` 先过权限门，再发 `tools/call`。
7. 返回 `content` 里的文本或 `structuredContent`；`isError=true` 收敛成 `{"ok": false, "error": ...}`，不打断整轮对话。

### 函数卡片
| 函数 | 归属 | 参数 | 返回 | 用错后果 |
|---|---|---|---|---|
| `load_servers(path)` | `mcp_client` | 配置文件路径 | `{name: ServerConfig}` | 不校验 `command` → 启动时才炸；相对 `cwd` 不按配置文件目录解析 → 找不到脚本 |
| `MCPClient.start()` | 单个 server | 无 | 无（失败抛异常） | 不设超时 → 一个坏 server 卡住整个启动 |
| `MCPClient._request(method, params, timeout)` | 单个 server | 方法、参数、超时 | `result` 字典 | 并发写同一 stdin 不加锁 → 响应串包；不按 id 匹配 → 拿错结果 |
| `MCPClient.list_tools()` | 单个 server | 无 | 原始工具列表 | 不处理 `nextCursor` → 只拿到第一页 |
| `MCPClient.call_tool(name, args)` | 单个 server | 原始工具名、参数 | `{ok, content/error}` | 把 `isError` 当成功 → 模型以为办成了 |
| `MCPManager._adapt_tool(server, cfg, raw)` | 管理器 | server 名、配置、原始工具 | 无（写入 `tools`/`_by_name`） | 不设上限 → 工具 schema 撑爆上下文；不判 `readOnlyHint` → 写入工具被当只读放行 |
| `MCPManager.call_tool(fn_name, args)` | 管理器 | 带前缀的函数名、参数 | 工具结果 | 不查权限 → 外部工具直接改你的文件/日程 |
| `tools.get_tools()` | 工具层 | 无 | 内置 + MCP schema | 只返回内置 → 模型永远看不到 MCP 工具 |

### 权限与隔离
- **只读**：`annotations.readOnlyHint=true` 直接放行；server 配置 `assume_read_only=true` 可把整台 server 当只读。
- **写入**：必须同时满足全局 `MCP_ALLOW_WRITE=1` 和 server 配置 `allow_write=true`，并且有确认回调；终端是 y/N，窗口是主线程 Qt 对话框（后台线程通过信号回主线程，不能直接开 `QMessageBox`）。
- **无回调**：默认拒绝，不猜用户意图。
- **失败隔离**：某个 server 启动失败、超时、进程退出，只进 `errors` 并跳过；`health_check` 报 FAIL，但内置任务/提醒/记忆不受影响。
- **注入风险**：工具描述和返回内容都来自外部 server，默认不完全可信；不把返回文本当系统指令执行，写入必须确认。

### 代价与边界
- 只支持 stdio；远程 HTTP/SSE、OAuth、断线重连、自动拉起都还没做。
- 一个 server 一个进程；server 挂了不会自动重启，要等下次启动。
- 工具最多暴露 `MCP_MAX_TOOLS=24` 个，单次请求超时 `MCP_TIMEOUT=20s`；工具太多会挤占上下文。
- `mcp_servers.json` 可能含本机路径/密钥，已加入 `.gitignore`；仓库只留 `mcp_servers.example.json`。

**验证**：`tests/test_mcp.py` 7/7（握手、发现、只读、写入拒绝、写入确认、坏命令隔离、无配置）；本地 demo server 真实跑通 `tools.get_tools()` 暴露 11 个工具、`call_tool()` 路由 echo 和 write_note。

---

## 决策 9：语音用 edge-tts 在线合成，Windows SAPI 兜底，语种与音色分开设置

### 场景
你希望 Andy 把回复读出来，最好音色自然；但网络断了、或者 edge 接口抽风时，不能连文字对话一起卡住。

### 两种做法
- **做法 A：只接一个云端 TTS。** 音色最好，但断网就哑，且每次都要等网络。
- **做法 B：在线为主 + 本地兜底。** 正常走 edge-tts；失败自动切 Windows SAPI；都失败就只显示文字。

### 决定（2026-11-26 初版，2026-11-27 修订为“语种与音色分离”）
**用做法 B。** 默认关闭，窗口勾选“语音”或 `.env` 设 `TTS_ENABLED=1` 才播；不默认打扰。

语种和音色拆成两套独立设置，不再用一个档位同时承担两件事：

- `language_mode`（回复语种）：`auto`、`zh-CN`、`zh-TW`、`en-US`、`en-GB`、`en-CA`、`en-HK`，默认 `auto`。它只决定模型用哪种语言回答。
- `voice_mode`（朗读音色）：`follow`、`zh-CN`、`zh-TW`、`en-US`、`en-GB`、`en-CA`、`en-HK`、`sapi`，默认 `follow`。它只决定 `edge-tts` 用哪个声音。
- `follow` 表示“跟着回复语种走”：中文用大陆中文音色、繁體用台灣音色、英文按所选地区选对应英文音色；`auto` 语种下再按文本中英文判断。
- 手动指定音色后，即使和回复语种不一致也允许保存。界面用 `mismatch_warning()` 提示“跨语言朗读可能不自然”，但不拦截；音质是否可用由用户试听决定。
- 旧设置自动迁移：旧 `voice_mode=zh/en/auto/offline` 转成“对应语言 + follow/sapi”；旧语种和音色同名的绑定档转成“同语种 + follow”。

| 回复语种 `language_mode` | 回复语言 |
|---|---|
| `auto` | 跟随提问语言 |
| `zh-CN` | 简体中文 |
| `zh-TW` | 繁體中文（台灣用語） |
| `en-US` | 美式英语 |
| `en-GB` | 英式英语 |
| `en-CA` | 加拿大英语 |
| `en-HK` | 清晰英文，香港语境 |

| 朗读音色 `voice_mode` | 实际音色 |
|---|---|
| `follow` | 按当前回复语种自动选：`zh-CN-YunxiNeural` / `zh-TW-HsiaoChenNeural` / `en-US-BrianMultilingualNeural` / `en-GB-RyanNeural` / `en-CA-LiamNeural` / `en-HK-SamNeural` |
| `zh-CN` | `zh-CN-YunxiNeural` |
| `zh-TW` | `zh-TW-HsiaoChenNeural` |
| `en-US` | `en-US-BrianMultilingualNeural` |
| `en-GB` | `en-GB-RyanNeural` |
| `en-CA` | `en-CA-LiamNeural` |
| `en-HK` | `en-HK-SamNeural` |
| `sapi` | Windows SAPI 系统语音 |

### 为什么拆开
初版把语种和音色绑成八档，选 `en-GB` 就同时切“英式英语回复 + `en-GB-RyanNeural` 朗读”。这适合“口音和语言一起换”的场景，但用户可能只想换回复语言、保留熟悉的中文音色，或者只想试另一个英文嗓子而不改回复语言。绑定档位无法表达这些组合，所以拆成两个独立键。

代价是允许出现跨语言组合：按地区/locale 设计的音色（`en-GB-RyanNeural`、`en-CA-LiamNeural`、`en-HK-SamNeural`、`zh-CN-YunxiNeural`、`zh-TW-HsiaoChenNeural`）念另一种语言时通常不自然，部分组合可能合成失败。`en-US-BrianMultilingualNeural` 是多语音色，跨语言相对更稳。因此设计成“提示但不阻止”，把最终判断交给用户试听，而不是替用户禁掉组合。

### 流程
1. `speak(text)` 先判开关；关闭直接返回 False。
2. `clean_tts_text()` 去代码块、行内代码、Markdown 链接、URL、HTML 标签、符号、emoji，压缩空白，超过 `TTS_MAX_CHARS=240` 按句号截断。
3. 新消息打断上一段：`stop(clear=True)` 停 pygame、清队列；工作线程取到新文本后清中断标记。
4. `pick_profile()` 定音色：显式 `voice_mode` 对应的音色优先；`follow` 时按当前 `language_mode` 选对应地区音色，`auto` 再按文本中英文判断；`sapi` 不选在线音色。
4.1 `set_language_mode(mode)` 只改回复语种状态，并同步给模型 `LANGUAGE_INSTRUCTIONS` 约束；它不再改 `TTS_VOICE`、`TTS_RATE`、`TTS_PITCH`。`set_voice_mode(mode)` 只改音色状态与 `TTS_VOICE/TTS_RATE/TTS_PITCH`，`follow` 清空显式音色，`sapi` 设 `speaker.prefer_offline=True`。旧设置档位在 `BaymaxWindow.__init__` 里迁移成这两个键，避免直接覆盖用户配置。
5. **2026-11-28 调整**：GUI 不再在流式阶段分句朗读；`_on_done()` 拿到完整 `reply` 后只调用一次 `speak(reply)`。`split_tts_text()` / `StreamFeed` 仍保留在模块和测试里，作为旧接口/兼容能力，但窗口不再使用。
6. `_play_edge()` 对整段文本只生成一个音频文件，再查缓存（`logs/tts/<sha1>.mp3`，key 含 voice/rate/pitch/volume/text），没有就 `edge_tts.Communicate(..., pitch=...)` 合成；失败重试 1 次，再退回 SAPI。
7. `_play_file()` 用 pygame 播放，轮询 `get_busy()`，被中断就 `music.stop()`；启动时 `warmup()` 预热音频设备。
8. edge 失败 → `_play_sapi()`：pyttsx3 新建 engine，按 lang 选中文或英文系统声音，`runAndWait()`；失败只警告一次。
9. `shutdown()` 停线程、清队列、退出 mixer。

### 函数卡片
| 函数 | 归属 | 参数 | 返回 | 用错后果 |
|---|---|---|---|---|
| `clean_tts_text(text)` | `voice` | 原始回复 | 可朗读文本 | 不清洗 → 把代码、URL、Markdown 符号全念出来 |
| `Speaker.speak(text, interrupt=True)` | 单例 `speaker` | 文本、是否打断 | bool | 阻塞调用 → 窗口卡住；不清队列 → 旧回复排队念 |
| `pick_profile(text)` | `voice` | 文本 | `{voice,rate,pitch,lang}` | 不按语言选 → 中文用英文音色；忽略显式音色 → 用户选了嗓子又被覆盖 |
| `split_tts_text(text, max_len)` | `voice` | 文本、段长 | 句子列表 | 旧接口，GUI 不再调用；保留给兼容/测试，误接回窗口会恢复逐句起播 |
| `StreamFeed.feed(delta)` | `voice` | 流式增量 | 完整句子列表 | 旧接口，GUI 不再调用；误接回窗口会恢复流式朗读 |
| `Speaker._play_edge(text)` | 内部 | 文本 | bool | 不设超时 → 网络挂起时 worker 卡死 |
| `Speaker._play_file(path)` | 内部 | mp3 路径 | bool | 不轮询中断 → 用户发新消息后还在念旧内容 |
| `Speaker._play_sapi(text, lang)` | 内部 | 文本、语言 | bool | 不按 lang 选 → 英文文本用中文声音念 |
| `set_language_mode(mode)` | `voice` | auto/zh-CN/zh-TW/en-US/en-GB/en-CA/en-HK（兼容 zh/en/offline） | 实际语种 | 把它当音色设置用 → 语种换了但嗓子没换，或反过来 |
| `set_voice_mode(mode)` | `voice` | follow/zh-CN/zh-TW/en-US/en-GB/en-CA/en-HK/sapi | 实际音色 | 只改语言不改它 → 音色仍停在旧嗓子；`sapi` 不清显式音色 → 在线音色仍被尝试 |
| `current_language_mode()` / `current_language()` | `voice` | 无 | 语种档位 / `zh`、`en` 或空 | 用 `TTS_VOICE` 反推语种 → 显式音色会误导判断 |
| `current_voice_mode()` | `voice` | 无 | `follow/sapi/地区档` | 把它当语种读 → 跨语言组合被误判 |
| `mismatch_warning(language, voice)` | `voice` | 语种、音色 | 提示文本或空串 | 不提示 → 用户选到不自然组合却不知道 |
| `language_instruction(mode)` | `prompts` | 语种档位 | 语言约束文本 | 不注入 → 模型跟着历史中文回答 |
| `language_choices()` / `voice_choices()` | `voice` | 无 | `[(key, label)]` | UI 写死档位 → 新语种/音色选不到 |
| `health_check()` | `voice` | 无 | bool | 只看 import 不看设备 → 有库但没声卡时仍报 OK（播放时会降级） |

### 代价与边界
- edge-tts 需要网络，整段合成耗时随文本长度增加；同一段有缓存，重复不再请求。
- 六套在线音色都真实存在于 edge-tts。语种与音色已解绑，允许跨语言组合，但不保证音质：按地区设计的音色念另一种语言通常不自然，部分组合可能合成失败；`en-US-BrianMultilingualNeural` 是多语音色，跨语言相对更稳。界面只提示，不替用户禁用组合。
- 英文语种只控制拼写/用词，地区口音由对应音色体现；模型不保证 100% 不混入美式拼写，必要时后续加拼写后处理。
- SAPI 音色比 edge 机械，语速/音量可调但情感有限；离线模式只能选系统已安装的声音，且不强制回复语种。
- 整段合成意味着长回复要等文字全部生成完才出声；`TTS_MAX_CHARS=240` 仍会截断超长内容，没有词级同步高亮。
- 播放依赖 pygame/SDL 音频设备；设备不可用时只显示文字，不反复重试。
- 长回复截断到 240 字，避免念完整篇报告；需要完整朗读可调大 `TTS_MAX_CHARS`。

**验证**：`tests/test_voice.py` 15/15（清洗、截断、音色路由、语种与音色独立、旧值迁移、跨语种提示、`follow` 跟随、整段一次合成、队列、降级、健康检查）；6 个选定音色真实合成成功（`logs/voice_check/`）；整段中文回复真实合成 1 个 mp3（5.376 秒，`logs/tts_whole_reply_check.mp3`）；真实模型 `brain.ask_baymax("你是谁？")` 在 `en-GB/en-HK/en-US/en-CA` 下均返回英文，在 `zh-TW` 下返回繁體中文，`zh-CN/auto` 保持中文。解绑后 `set_language_mode("en-GB")` + `set_voice_mode("zh-CN")` 仍保持英文回复、音色为 `zh-CN-YunxiNeural`，两项互不覆盖。

---

## 决策 9.1：语音输入选 Vosk 离线小模型，不接云端识别（2026-11-28）

### 场景
Wen 想不敲键盘，直接说“明天下午三点提醒我交周报”，文字进输入框后再确认发送。要求录音不出本机、安装不复杂、在 PyQt6 窗口里不卡 UI；不要为了一个语音输入引入 torch、CUDA 或几个 GB 的依赖。

### 两种做法
- **做法 A：在线识别 API（Google/Whisper API 等）。** 识别准、模型不占硬盘，但录音要上传，网络不稳就不可用，还要处理密钥与费用。
- **做法 B：本地 Vosk 中文小模型 + `sounddevice`。** 约 42MB，CPU 可跑，不需要 torch；识别在本地完成。准确率不如大模型，嘈杂环境更明显。

### 决定
**用做法 B。** 先保证“离线、能装、能跑”，不把识别准确率押在云端；模型外置到 `models/`，不塞进仓库和 exe。

### 流程
1. `core/asr.py` 懒加载 `vosk.Model`；`model_available()` 只检查目录和 `am/`，不阻塞启动。
2. `record_until(stop_event)` 用 `sd.RawInputStream` 采 16kHz / 单声道 / int16，`AcceptWaveform` 拿分段结果，`PartialResult` 回填临时文本，`FinalResult` 收尾。
3. `normalize_text()` 去掉汉字之间的空格，保留英文单词间空格；多段停顿用逗号连接。
4. `ASRWorker(QThread)` 把加载、录音、识别放到子线程，通过 `partial/done/error/state` 回主线程；按钮点一下开始、再点一下停止，结果只填输入框，不自动发送。
5. `send()` 时若还在录音，先停并丢弃迟到的 ASR 结果，避免把文字又写回输入框；`closeEvent()` 停线程并等待退出。

### 代价与边界
- 小模型对安静环境短句够用；口音、嘈杂环境、长句准确率会下降，标点不保证。
- 首次加载模型有几百毫秒到数秒开销；模型缺失/依赖缺失/麦克风打不开时给可读提示，键盘输入不受影响。
- 没有唤醒词、没有流式云端识别、没有说话人分离；真人麦克风端到端仍需复测。

**验证**：`tests/test_asr.py` 7/7；真实模型 `vosk-model-small-cn-0.22` 完整下载 43,898,754 字节，识别中文 TTS 样本输出“你好我是安迪”；`sounddevice` 识别到本机麦克风阵列，16kHz/单声道/int16 参数校验通过。

---

## 决策 10：日期/星期/时间本地确定性回答，不交给模型

### 场景
Andy 在窗口里回答“现在是 2026年11月27日 星期日 14:02”：日期对，星期和时间都错；用户追问“时间错了吧”，它仍重复同一句。系统实际时间是 `2026-11-27 19:49 星期五`。动态时间文本本身注入正确，是模型忽略/幻觉了星期和时间。

### 两种做法
- **做法 A：继续靠 prompt 约束。** 成本最低，但模型仍可能不看注入的时间，同类错误会复发。
- **做法 B：基本问答走本地时钟，模型回复再做一次校准。** 日期/星期/几点这类“查表就能答”的问题不调模型；通用回复里出现“今天/完整日期 + 星期/时间”时，用 `datetime.now()` 纠正。

### 决定（2026-11-27）
**用做法 B。** 在 `ask_baymax()` 入口、模型调用之前拦截短句问法；模型回复落地前再跑 `calibrate_reply_time()`。条件句（“如果今天是星期日”）不改，避免把假设改成事实。

### 流程
1. `answer_basic_query(text)` 先做标点/空白归一化；超过 16 字或含“提醒/明天/下周”等任务词直接放行。
2. 命中“今天星期几 / 今天是几号 / 现在是几点”等固定问法时，用本机 `datetime.now()` 生成答案，记一条 user/assistant 事件后直接返回，不调用模型。
3. 未命中的正常对话走模型；回复返回后 `calibrate_reply_time()` 检查“现在是/今天是 + 完整日期 + 星期 [+ 时间]”。
4. 日期可解析时按该日期重算星期；如果日期就是今天，时间也换成当前 `HH:MM`；非今日日期只校星期、保留原时间。
5. 匹配位置前 6 个字含“如果/假如/假设/要是/若/不是/并非/除非”时跳过，避免改坏条件句。
6. 校准发生时写一条 `[brain] 校准时间表述` 日志，便于复盘模型又乱答。

### 函数卡片
| 函数 | 归属 | 参数 | 返回 | 用错后果 |
|---|---|---|---|---|
| `answer_basic_query(text, now=None)` | `brain` | 用户原话、可选时间 | 本地答案或 `None` | 拦截过宽 → 把“明天提醒我”当时间问答；过窄 → 模型继续瞎猜 |
| `calibrate_reply_time(reply, now=None)` | `brain` | 模型回复、可选时间 | 校准后的回复 | 不设条件句保护 → 把“如果今天是星期日”改成星期五 |
| `current_time_text()` | `brain` | 无 | 注入 prompt 的时间文本 | 只注入不校验 → 模型仍可能忽略它 |

### 代价与边界
- 只覆盖短句、明确问法；“下周五几点”“三天后星期几”仍交给模型/后续日期解析器。
- 依赖本机系统时区与时钟；系统时间本身错了，回答也会错。
- 校准只处理“完整日期 + 星期”这种强格式，不猜模糊表达。
- 拦截会跳过模型，因此这类问题不会有模型的额外解释或延伸建议。

**验证**：`tests/test_basic_answers.py` 8/8；`ask_baymax` 实跑 `今天星期几`、`现在是几点`、`今天是几号` 均返回本机时间，且不触发模型调用。

---

## 决策 11：记忆按五类块存，改值留历史，知识按空间分块

### 场景
Wen 先说“我喜欢跑步”，过几天说“我改主意了，喜欢游泳”；又导入了几份软考笔记，问“关键路径是什么”。如果系统只保存最后一次值，就说不清“我什么时候改的”；如果资料没有来源，回答就不可核对。

### 怎么做
- 事实表加 `block`：`persona`（身份）、`human`（稳定偏好/健康/习惯）、`projects`（项目）、`episodic`（考试/截止等阶段节点）、`procedural`（协作规则）。旧 predicate 自动映射，未知默认 `human`，面板可改。
- 事实表加 `source/status/valid_from/valid_to/superseded_by`；`memory_revisions` 保存每次新旧值、时间、原因。相似文本合并也先写 revision；用户明确改主意时 `replace=true`，旧记录标 `superseded`，不删除。
- `consolidate()` 只合并完全重复条目，不做“同 predicate 全部覆盖”；每日一次，避免每轮扫全表。不同偏好可以并存（跑步 + 游泳），不会被误判成冲突。
- 知识空间固定四类：软考/求职/Baymax/课程。`knowledge_docs` 存文档元数据，`knowledge_chunks` 存片段；同空间同 sha 跳过，同路径改内容替换片段。回答上下文注入 `[文档#片段]`。
- 检索用本地关键词覆盖度，不调 embedding；按 `min_score` 过滤，宁少勿滥。
- 周复盘读任务、提醒、记忆 revision，输出一页 Markdown；对话里通过 `weekly_review` 工具调用。

### 代码入口
- `core/db.py::_migrate_semantic_facts`、`core/memory.py::upsert_fact/consolidate/update_memory`
- `core/rag.py::import_file/search_knowledge`、`core/review.py::weekly_review`
- 桌面 `MemoryPage/KnowledgePage`；脚本 `scripts/memory_blocks_eval.py`、`scripts/weekly_review.py`

### 代价与边界
- 记忆块是规则映射，不是模型分类；临时事件可能落进 `human`，需要面板纠正。
- 知识检索没有向量召回，跨句同义改写会漏；PDF 只支持有文字层，扫描件没有 OCR。
- citation 只到片段级，没有页码/字符偏移；同名文档可能同名 citation。
- `memory_revisions` 会随改值增长，目前没有轮转；个人规模可接受，上千条后再归档。

---

## 决策 12：所有写/执行/联网走同一道五级权限闸门，审计只留脱敏指纹

### 场景
Wen 说“帮我把这三个任务都标完成”。模型可能一次发三个 `task_update`，也可能把“标完成”理解成“删除”。之前工具直接执行，用户只看到结果，既没有“要不要确认”的机会，出问题也查不到是谁、在哪个回合、带了什么参数。

### 两种做法
- **A 工具各自判断**：每个工具自己弹确认。简单，但 17 个工具会有 17 套口径，新增工具容易漏。
- **B 统一闸门 + 审计**：`core/permissions.py` 按五级判定，`core/audit.py` 统一落库，工具只声明级别。

### 决定（2026-11-29）
采用 B。默认 `read=allow、write_local=confirm、execute=confirm、network=confirm、account=deny`；可用 `PERMISSION_POLICY="execute=allow,network=deny,..."` 覆盖单级。`request(tool, permission, session_id, turn_id)` 只判定不执行，返回 `allow/confirm/deny/auto/missing`；**没有确认通道时返回 `missing` 并拒绝**，不默认放行。`APPROVAL_MODE=ask|auto` 只影响“是否需要真人点确认”，不改变级别本身。

审计落 `audit_log`，字段：`ts/turn_id/user/source/tool/permission/args_digest/decision/executed/ok/error/duration_ms`。`redact()` 命中 `api_key/token/secret/password/authorization/cookie/session/credential` 的键写 `****`，单值截 120 字、整条截 500 字。`stats()["unapproved_executed"]` 专门统计“决策是 deny/missing 却 executed=1”的脏数据，测试与审计脚本都断言为 0。

### 代码入口
- `core/permissions.py::permission_of/request/set_confirm/set_auto/clear_confirm/clear_auto/summary/health_check`
- `core/audit.py::redact/args_fingerprint/record/recent/stats/clear/health_check`
- `core/brain.py::run_calls`：`tool_start → 重复判定 → approval_request → request → 调用(preapproved=True) → audit.record`
- `core/tools.py::TOOL_PERMISSIONS`（与 `TOOL_REGISTRY`/`TOOLS` 严格同名，`health_check` 校验三方一致）

### 代价与边界
- 连续写多个任务会逐个弹窗；`auto` 模式能省事，但等于放弃人工把关，只给受信任脚本/测试用。
- 审计只留指纹与截断参数，事后能查到“调了什么工具、参数多长、是否成功”，但**不能还原完整参数原文**——这是有意的取舍。
- `account` 级目前只有拒绝位，没有真实支付/登录工具可挂。

---

## 决策 13：网页只读走白名单 + 手动重定向复核，桌面只开固定应用

### 场景
“帮我查一下 Python 的 `asyncio` 文档”会触发 `web_fetch`；“打开记事本”会触发 `desktop_open`。如果直接 `requests.get(任意 URL)` 或 `os.system(用户给的命令)`，一句“打开 powershell 算个 1+1”就能执行任意命令。

### 两种做法
- **A 交给模型自由发挥**：给通用 `http_get`/`shell` 工具。能力最强，风险不可控。
- **B 收窄到白名单 + 明确降级**：联网只允许 9 个技术域名，桌面只允许 9 个应用，做不到就明确说“不可用”。

### 决定（2026-11-29）
采用 B。

- 联网：`docs.python.org, developer.mozilla.org, github.com, learn.microsoft.com, zhihu.com, csdn.net, juejin.cn, baike.baidu.com, open.bigmodel.cn`；只允许 `http/https`；解析后命中私有/回环/链路本地地址直接拒（`BROWSER_ALLOW_LOCAL=1` 才放行）；重定向手动跟最多 3 跳且**每跳重新过白名单**；响应上限 3 MB、正文抽 4000 字、超时 15 秒；不执行 JS。
- 桌面：`notepad/calculator/explorer/paint/cmd/edge/chrome/vscode/taskmgr`，`shutil.which` + Program Files 兜底，`Popen` 不走 shell，参数按列表传；`click_control` 必须“窗口标题 + 控件名”，依赖 `uiautomation`，没装就返回不可用，**不按坐标兜底**（坐标点击等于绕过控件语义，误点风险高）。
- 系统提示里加“执行边界”段与两条 fewshot，模型知道被拒时该怎么向用户解释，而不是换着法子重试。

### 代码入口
- `core/browser.py::check_url/_http_get/fetch/html_to_text/_pick/screenshot/history`
- `core/desktop_ops.py::open_app/list_windows/screenshot/focus_window/click_control`
- `core/tools.py::web_fetch/desktop_open/desktop_windows/desktop_screenshot/desktop_click`

### 代价与边界
- 白名单外的好网站打不开，需要用户自己粘内容或改 `BROWSER_ALLOWED_DOMAINS`。
- 正则抽正文对 SPA 无效；截图依赖本机 Edge/Chrome。
- 白名单是“域名后缀匹配”，`evil-github.com` 这类会被拒，但同域下的恶意页面仍可能被读到——只读不执行，风险可控。
- `desktop_click` 当前实际不可用（未装 `uiautomation`），这是诚实降级，不是遗漏。

---

## 决策 14：模型层四 provider + 只在首次失败时切一次兜底

### 场景
主要用智谱 `glm-4-flash`；但有时想换 OpenAI，或在断网时用本机 Ollama。如果代码里写死一个 SDK，换模型要改代码；如果每次都重试兜底，会把一次故障放大成多次等待。

### 怎么做
- `LLM_PROVIDERS` 统一成 OpenAI 兼容结构：`zhipu/openai/ollama/lmstudio`，各有 `base_url/default_model/env_key/needs_key`。
- `client()` 按 provider+key+base_url 缓存客户端；本地 provider 不要求 Key。
- `switch_to_fallback()` 只在主 provider 首次失败时切一次，并在状态里标 `degraded`；同一次对话不再来回切。
- `ping()` 做一次最小请求验证 Key/连通性；`describe()` 给界面和日志用。
- `health_check()` 只看结构（provider 认识、base_url/model 非空），**不把“没配 Key”判成“模块坏”**——Key 状态由 `configured()` 单独表达。

### 代码入口
- `core/llm.py::provider_config/client/switch_to_fallback/ping/describe/configured/health_check/reset`
- `core/brain.py::_stream_once`（失败后切兜底重试一次）

### 代价与边界
- 兜底只切一次：如果兜底也失败，直接把错误抛给用户，不再继续试。
- 不同 provider 的模型能力差异没有做适配（工具调用格式、上下文长度），换模型可能需要调 prompt。
- `health_check` 变“结构自检”后，不会因为缺 Key 报红；这是有意为之，避免打包环境误判，但意味着“绿灯”不等于“能用”，要看 `configured()`。

---

## 决策 15：例程先预览再进对话，安静时段跨午夜，当天只跑一次

### 场景
早间简报如果直接往聊天框里塞一大段，用户可能正在开会；面试提醒如果每天同一句，会变成噪音。另一方面，例程又不能在半夜弹。

### 怎么做
- 配方放 `capabilities/recipes/*.yaml`：`name/schedule/build/limit_minutes/keywords`。
- `parse_quiet("23:00-07:30")` 支持跨午夜；`in_quiet()` 判断当前是否在窗口内；`quiet_end()` 给“下次可打扰时间”。
- `due_now()`：`daily` 看 `at` + `limit_minutes`；`interval` 看 `every_minutes` 与 `start-end` 区间。
- `build()` 三类：`overview`（任务+提醒概览）、`deadline`（24 小时内截止，没压力返回 skip）、`interview`（3 天内关键词命中，没有返回 skip）。
- `run()` 先查安静时段与 `routine_runs`（name + 当天主键）去重，再返回内容但**不直接插入对话**；桌面弹 `RoutineDialog` 预览，点“收下”才进对话，“稍后再看”只关窗。
- `RoutineRunner` 每 60 秒 tick 一次，跑在后台线程；窗口关闭时 `stop()`。

### 代码入口
- `core/routine.py::parse_quiet/in_quiet/quiet_end/due_now/build/run/check_all/RoutineRunner`
- `desktop/main_window.py::RoutineBridge/RoutineDialog/_on_routine_preview`

### 代价与边界
- 60 秒 tick 意味着触发误差 ≤60 秒；程序关着不触发。
- 当天去重按 name，不按内容：同一天改了配方参数也不会重跑。
- 预览需要人点“收下”，无人值守时不会自动进对话——这是有意的，避免噪音。

---

## 决策 16：程序目录与用户数据解耦，能力目录可插拔，打包收全 conda DLL

### 场景
源码跑的时候数据就在仓库根；一旦打成 exe，如果还往 exe 目录写数据库，Program Files 下会因权限失败，升级也会覆盖用户数据。另一方面，“加一个技能/配方”不该重新打包。

### 怎么做
- `APP_DIR`：源码=仓库根，打包=exe 目录；`USER_DATA_DIR`：`ANDY_HOME` > 打包时 `%LOCALAPPDATA%\Andy` > 源码时仓库根。
- `.env` 先读程序目录、再读用户目录且后者覆盖；`migrate_legacy_data()` **只复制不删除**，同名跳过。
- `capabilities/{mcp,skills,recipes,plugins}` 四插槽；首次播种 3 个配方、示例技能、示例插件；启停写 `capabilities_state.json`；`skill_catalog()` 只注入一行式目录（≤12 条/900 字），`read_skill()` 做 realpath 校验防目录穿越；插件只校验 `api_version==1`，不执行代码。
- 打包：PyInstaller onedir + `console=False`；`collect_submodules` 收 pyttsx3/edge_tts/vosk/sounddevice/pygame/docx/pypdf；排除 tkinter/matplotlib/pandas/scipy/PyQt5/PySide6；**必须收集 `sys.base_prefix\Library\bin\*.dll`**。

### 代码入口
- `config.py::APP_DIR/USER_DATA_DIR/migrate_legacy_data/paths_report`
- `core/capabilities.py::ensure_layout/scan/skill_catalog/read_skill/recipes/recipe/set_enabled`
- `desktop/wizard.py::SetupWizard/save_env/needs_setup/run_cli_setup`
- `packaging/andy.spec`、`packaging/build.ps1`、`scripts/smoke_package.py`

### 代价与边界
- conda 的 `Library\bin` 全量收（68 个 DLL、18.4 MB），产物 189.6 MB；换 pyenv/系统 Python 时该目录可能不存在，spec 需要相应调整。
- 只做了 onedir，没做 onefile（onefile 每次启动解压更慢，且更容易被杀软误报）。
- 没在“从未装 Python”的干净机器验证；包未签名，SmartScreen 会提示。
- 插件不执行代码，所以“插件”目前只是清单占位；真正的外部能力走 MCP。

---

## 附录 A：参数总表

| 参数 | 值 | 出处 | 作用 | 调大/调小的后果 |
|---|---|---|---|---|
| `HISTORY_LIMIT` | 6 轮（12 条消息） | `config.py` | 原样注入的最近对话 | 调大 → 上下文变长、更贵更慢；调小 → 更容易忘刚说的话 |
| `CONTEXT_TOKEN_BUDGET` | 2500 | 同上 | 记忆注入上限（估算） | 调大 → 可能挤掉历史；调小 → 概览/召回被裁 |
| `MAX_TOOL_ROUNDS` | 4 | 同上 | 工具循环上限 | 调大 → 复杂任务更能跑完，但可能拖很久 |
| 召回条数 `top_k` | 3 | `memory.search_events` | 最终注入几条 | 调大 → 噪声挤预算 |
| 向量模型 | embedding-3（2048 维） | `config.py` | 语义侧 | 换模型必须重建全部向量，阈值要重标 |
| `EMBED_TOPK` | 10 | 同上 | 向量候选条数 | 调大 → 漏得少但噪声多 |
| `EMBED_MIN_SCORE` | 0.10 | 同上 | 中心化余弦下限 | 调低 → 误召回；调高 → 换说法漏召回 |
| `EMBED_MARGIN` | 0.06 | 同上 | 只保留接近最高分的候选 | 调大 → 候选更少、更保守 |
| `EMBED_MIN_CORPUS` | 8 条 | 同上 | 少于这个数不做去均值 | 调小 → 小库也能中心化，但容易把方向抹平 |
| `EMBED_SMALL_SCORE` | 0.45 | 同上 | 小语料下的余弦下限 | 调高 → 更保守；调低 → 噪声多 |
| `RECENCY_HALF_LIFE_DAYS` | 120 天 | 同上 | 时间衰减半衰期 | 调小 → 更偏好新事 |
| `RECENCY_MIN_WEIGHT` | 0.35 | 同上 | 衰减下限 | 调大 → 老事不至于完全沉底 |
| `RECALL_SIM_GATE` | 0.80 | 同上 | 低于最高分 80% 且非双路命中的候选丢弃 | 调高 → 更干净但可能漏；调低 → 噪声多 |
| `RECALL_INTENT_BOOST` | 0.08 | 同上 | 问句与内容同主题的加分 | 调大 → 主题词影响过强；调小 → 短句区分力不足 |
| `RRF_K` | 60 | 同上 | 融合平滑常数 | 调大 → 名次差异影响变小 |
| 关键词阈值 | 0.35 | `memory._keyword_candidates` | 关键词侧下限 | 调低 → "今天""了"造成误召回 |
| `EMBED_BACKFILL_MAX` | 400 条/轮 | 同上 | 每轮后台补多少向量 | 调大 → 补得快，但一次占用接口更久 |
| `MCP_ENABLED` | 1 | `config.py` | MCP 总开关 | 设 0 → 只加载内置工具，不启动任何 MCP 进程 |
| `MCP_TIMEOUT` | 20 秒 | 同上 | 单次 MCP 请求超时 | 调小 → 慢 server 被频繁判死；调大 → 卡住更久 |
| `MCP_MAX_TOOLS` | 24 | 同上 | 最多暴露给模型的 MCP 工具数 | 调大 → schema 挤占上下文 |
| `MCP_ALLOW_WRITE` | 0 | 同上 | 写入型 MCP 工具总开关 | 设 1 仍需 server 级 `allow_write` + 逐次确认 |
| `TTS_ENABLED` | 0 | 同上 | 语音总开关 | 设 1 启动即开；也可用窗口复选框 |
| `language_mode`（QSettings） | `auto` | `desktop/main_window.py` | 回复语种 | 和音色混用 → 改语言时误换嗓子 |
| `voice_mode`（QSettings） | `follow` | 同上 | 朗读音色 | 设为 `sapi` 时仍保留显式在线音色 → 会先尝试在线合成 |
| `TTS_VOICE` | 空 | 同上 | 留空=按语言自动；填了=强制音色 | 填错音色名 → 合成失败，退回 SAPI |
| `TTS_VOICE_ZH` | `zh-CN-YunxiNeural` | 同上 | 大陆中文音色 | 换音色要清 `logs/tts` 缓存或改配置后重播 |
| `TTS_VOICE_ZH_TW` | `zh-TW-HsiaoChenNeural` | 同上 | 台灣中文音色 | 同上 |
| `TTS_VOICE_EN` | `en-US-BrianMultilingualNeural` | 同上 | 自动模式英文音色 | 同上 |
| `TTS_VOICE_EN_US` | `en-US-BrianMultilingualNeural` | 同上 | 美式英语音色 | 同上 |
| `TTS_VOICE_EN_GB` | `en-GB-RyanNeural` | 同上 | 英式英语音色 | 同上 |
| `TTS_VOICE_EN_CA` | `en-CA-LiamNeural` | 同上 | 加拿大英语音色 | 同上 |
| `TTS_VOICE_EN_HK` | `en-HK-SamNeural` | 同上 | 香港英语音色 | 同上 |
| `TTS_RATE_ZH/EN` | `+0%` / `+0%` | 同上 | 中/英语速 | 调大 → 更快但听不清 |
| `TTS_PITCH_ZH/EN` | `+0Hz` / `+0Hz` | 同上 | 中/英音调 | 调太低 → 声音发闷 |
| `TTS_RATE/PITCH` | `+0%` / `+0Hz` | 同上 | 强制 `TTS_VOICE` 时的参数 | 与固定音色配合使用 |
| `TTS_CHUNK_CHARS` | 80 字 | 同上 | 兼容旧配置；当前整段合成不再分句 | 改它不会再影响起播时机；误接回旧 `split_tts_text` 才生效 |
| `TTS_MAX_CHARS` | 240 字 | 同上 | 单次播报上限 | 调大 → 长回复念很久 |
| `TTS_SAPI_RATE` | 175 | 同上 | SAPI 兜底语速 | 调大 → 更急促 |
| `ASR_ENABLED` | 1 | `config.py` | 语音输入开关 | 设 0 → 按钮提示已关闭 |
| `ASR_MODEL_DIR` | `models/vosk-model-small-cn-0.22` | 同上 | 离线模型目录 | 路径错/缺 `am/` → 语音输入报模型不完整 |
| `ASR_SAMPLE_RATE` | 16000 | 同上 | 麦克风采样率 | 与模型不匹配 → Vosk 初始化/识别异常 |
| `ASR_BLOCK_SIZE` | 4000 | 同上 | 每次读的 PCM 帧数 | 太小 → 读得频繁；太大 → 停止响应变慢 |
| `ASR_MAX_SECONDS` | 30 | 同上 | 单次录音上限 | 调大 → 可录更长，但误触时占麦克风更久 |
| `TICK_SECONDS` | 30 秒 | `scheduler.py` | 心跳间隔 | 调小 → 更准但唤醒多 |
| `MISS_GRACE_MINUTES` | 10 分钟 | 同上 | 迟到多久算"错过"（≤10 分钟算"刚到点"，也会补发） | 调小 → 更多被标成"错过"；调大 → 更多算"刚到点" |
| 事实长度 | 1~60 字 | `memory.extract_facts` | 单条事实上限 | 调大 → 注入变长 |
| 去重相似度 | > 0.9 | `memory.upsert_fact` | 判定"同一条" | 调低 → 不同事实被合并 |
| 标题匹配阈值 | 0.45 | `tasks.find_by_title` | 兜底按标题找任务 | 调低 → 可能改错任务 |
| 对话温度 | 0.5 | `brain._stream_once` | 随机性 | 调高 → 更活泼但更不守规则 |
| `ANDY_HOME` | 空 | `config.py` | 用户数据根目录；空=按源码/打包自动定 | 指到只读目录 → 建库失败 |
| `APPROVAL_MODE` | `ask` | 同上 | `ask` 需真人确认，`auto` 直接放行并记 `decision=auto` | 设 `auto` → 失去人工把关，只给测试/受信任脚本 |
| `PERMISSION_POLICY` | 空 | 同上 | 覆盖单级策略，如 `execute=allow,network=deny` | 写错级别名 → 该级回落默认值 |
| `LLM_PROVIDER` | `zhipu` | 同上 | 主 provider：`zhipu/openai/ollama/lmstudio` | 写错 → 启动日志报未知 provider，回落 zhipu |
| `LLM_FALLBACK` | 空 | 同上 | 兜底 provider，只在首次失败时切一次 | 与主 provider 相同 → 等于没兜底 |
| `BROWSER_TIMEOUT` | 15 秒 | 同上 | 单次网页请求超时 | 调大 → 卡住更久 |
| `BROWSER_MAX_BYTES` | 3 MB | 同上 | 响应体上限，超了截断 | 调大 → 内存与解析耗时上升 |
| `BROWSER_MAX_CHARS` | 4000 | 同上 | 抽正文后送模型的字数 | 调大 → 上下文变长 |
| `BROWSER_ALLOW_LOCAL` | 0 | 同上 | 是否允许解析到内网/回环 | 设 1 → 可读本机服务，风险自负 |
| `ROUTINE_ENABLED` | 1 | 同上 | 是否启动例程心跳 | 设 0 → 只有手动预览能触发 |
| `ROUTINE_TICK_SECONDS` | 60 秒 | 同上 | 例程检查间隔 | 调小 → 更准但唤醒多 |
| `QUIET_HOURS` | `23:00-07:30` | 同上 | 安静时段，支持跨午夜 | 清空 → 回到默认窗口 |

**说明**：token 预算是估算（中文 1 字≈1、其它 4 字符≈1），不是精确计费；实际消耗以服务商计费为准。

---

## 附录 B：代码地图

| 你关心的事 | 去哪个文件 | 关键函数 |
|---|---|---|
| 名字、路径、上限、模型 | `config.py` | — |
| 建表、连接、事务 | `core/db.py` | `init_db` / `execute` / `query` |
| 历史、事实、上下文、混合检索 | `core/memory.py` | `log_event` / `extract_facts` / `upsert_fact` / `build_context` / `search_events` / `backfill_vectors` / `consolidate` |
| 五类记忆块、改值历史、面板数据 | `core/memory.py` + `core/db.py` | `block_for` / `update_memory` / `set_memory_status` / `memory_revisions` |
| 知识空间、文档导入、片段检索 | `core/rag.py` | `import_file` / `search_knowledge` / `list_docs` / `get_chunks` |
| 周复盘 | `core/review.py` | `weekly_review` / `save_weekly_report` |
| 权限分级与确认通道 | `core/permissions.py` | `permission_of` / `request` / `set_confirm` / `set_auto` / `summary` |
| 审计记录与脱敏 | `core/audit.py` | `redact` / `args_fingerprint` / `record` / `recent` / `stats` / `clear` |
| 网页只读、白名单、正文抽取 | `core/browser.py` | `check_url` / `fetch` / `html_to_text` / `screenshot` / `history` |
| 桌面应用白名单、窗口、截图 | `core/desktop_ops.py` | `open_app` / `list_windows` / `screenshot` / `focus_window` / `click_control` |
| 模型 provider、兜底、自检 | `core/llm.py` | `provider_config` / `client` / `switch_to_fallback` / `ping` / `describe` |
| 定时例程、安静时段 | `core/routine.py` | `parse_quiet` / `in_quiet` / `due_now` / `build` / `run` / `RoutineRunner` |
| 能力目录、技能、插件 | `core/capabilities.py` | `ensure_layout` / `scan` / `skill_catalog` / `read_skill` / `set_enabled` |
| 首次向导 | `desktop/wizard.py` | `SetupWizard` / `save_env` / `needs_setup` / `run_cli_setup` |
| 打包 | `packaging/andy.spec` / `packaging/build.ps1` | onedir、`Library\bin\*.dll`、体积统计 |
| 向量化、余弦、向量缓存 | `core/embedding.py` | `embed_texts` / `embed_query` / `cosine` / `to_blob` |
| 任务、子任务、进度、概览 | `core/tasks.py` | `create_task` / `update_task` / `find_by_title` / `today_overview` |
| 提醒规则、心跳、补发 | `core/scheduler.py` | `parse_expr` / `compute_next` / `create_reminder` / `Scheduler` |
| 工具清单、执行、错误兜底 | `core/tools.py` | `get_tools` / `TOOL_REGISTRY` / `call_tool` |
| MCP 协议、工具发现、权限门 | `core/mcp_client.py` | `load_servers` / `MCPClient` / `MCPManager` / `make_function_name` |
| MCP demo server | `scripts/mcp_demo_server.py` | `echo` / `now` / `write_note` |
| 语音清洗、合成、播放 | `core/voice.py` | `clean_tts_text` / `Speaker` / `health_check` |
| 离线语音识别 | `core/asr.py` | `model_available` / `load_model` / `record_until` / `recognize_wav` / `normalize_text` / `status` |
| 对话、工具循环、时间拦截 | `core/brain.py` | `ask_baymax` / `_stream_once` / `needs_time_clarify` |
| 事件协议、一次对话的运行时 | `core/agent_runtime.py` | `AgentRuntime.run` / `new_turn_id` |
| JSONL 轨迹读写 | `core/trajectory.py` | `TrajectoryWriter` / `read_trajectory` / `last_turn_id` |
| 首位用户建档 | `core/profile.py` | `ensure_first_user` / `get_user_name` |
| 窗口、看板、提醒浮层 | `desktop/main_window.py` | `BaymaxWindow` / `TaskPage` / `ReminderPage` / `MemoryPage` / `KnowledgePage` |
| 人设、示例 | `prompts.py` | `SYSTEM_PROMPT` / `build_system_prompt` |

---

## 附录 C：怎么自己验证这些说法

| 想验证 | 命令 | 预期 |
|---|---|---|
| 参数和上限 | `python -c "import config; print(config.HISTORY_LIMIT, config.CONTEXT_TOKEN_BUDGET)"`（在项目根目录） | `6 2500` |
| 检索效果对照 | `python scripts/check_retrieval.py` | 建独立小库，打印关键词/向量/混合三列；换说法问句应出现在向量列 |
| 向量索引状态 | `python scripts/backfill_embeddings.py --status` | 显示事件数、已建向量数、待补数 |
| 手动补向量 | `python scripts/backfill_embeddings.py --limit 200` | 打印本次补了多少、剩余多少 |
| 上下文与 token | `python scripts/smoke_core.py --no-llm` | 第 5 节打印上下文与 token 数（离线，自动关向量） |
| 提醒规则算得对不对 | `python -m core.scheduler` | 打印 once/daily/weekly 的 `compute_next` 结果 |
| 工具是否真的执行 | `python scripts/check_multi_tool.py` | 日志出现 `[tool] task_update ... -> True`；脚本每次跑用独立测试库，不污染正式数据 |
| 建档内容 | `python scripts/init_user.py --show` | 显示 Wen / 2026-11-25 / Andy |
| 单元测试 | `python -m pytest tests -q` | 192 passed（Phase 2 58 + Phase 3 28 + 存量 106） |
| 权限闸门 | `python -m pytest tests/test_permissions.py tests/test_audit.py -q` | 11 + 8 passed：读放行、写/执行确认、拒绝不执行、密钥打码、`unapproved_executed=0` |
| 网页与桌面边界 | `python -m pytest tests/test_browser.py tests/test_desktop_ops.py -q` | 12 + 9 passed：白名单/内网/重定向、9 应用、任意命令拒绝、`uiautomation` 缺失降级 |
| 例程 | `python -m pytest tests/test_routine.py -q` | 18 passed：跨午夜安静时段、daily/interval、三类预览、当天去重 |
| 能力与路径 | `python -m pytest tests/test_capabilities.py tests/test_paths.py tests/test_llm.py -q` | 12 + 7 + 9 passed |
| 打包冒烟 | `pwsh packaging/build.ps1` 后 `python scripts/smoke_package.py` | 10/10 PASS，产物约 190 MB，自检 8.3 秒退出 |
| 三张验收截图 | `python scripts/shots_phase23.py` | `docs/images/{capability_panel,routine_preview,setup_wizard}.png` |
| 基本问答校准 | `python -m pytest tests/test_basic_answers.py -q` | 16 passed：星期/日期/几点本地回答，任务句不拦截，错误时间纠正，条件句不误改 |
| MCP 协议与权限 | `python -m pytest tests/test_mcp.py -q` | 7 passed：握手、发现、只读、写入拒绝/确认、坏命令隔离 |
| MCP 真实配置 | 复制 `mcp_servers.example.json` 为 `mcp_servers.json`，启动 `python main.py --selftest` | 日志出现“MCP：1 个 server，3 个工具” |
| 语音清洗与降级 | `python -m pytest tests/test_voice.py -q` | 15 passed |
| 语音真实链路 | 勾选窗口“语音”并打开“语言/音色”，或 `python main.py --cli --voice --lang en-GB --voice-mode zh-CN` | 语种和音色可分别切换；中文提问选英文语种也会英文回答；跨语言组合有提示但可保存；断网退回 SAPI 或只显示文字 |
| 离线功能审计 | `python scripts/functional_audit.py` | 67 项全 PASS，独立库 |
| 记忆检索评测 | `python scripts/memory_eval.py` | 混合 R@1 100% / R@3 100% / MRR 1.00 / 噪声 0.10 |
| 任务场景评测 | `python scripts/task_eval.py` | 18 场景 19/19 PASS（真调模型） |
| 多轮连续对话 | `python scripts/chat_flow.py` | 11 轮 4/4 PASS |
| 假报喜拦截 | `pytest tests/test_regressions.py -q -k fake` | 2 项通过：重试后真实落库；一直不调工具时如实告知 |
| 界面 | `python main.py --selftest` | 约 4 秒后退出，17 项检查全 OK，`logs/selftest_window.png` |

---

## 附录 D：已知边界（还没做和做不精确的地方）

按"影响大小"排序，都是如实记录，不是藏起来的坑。

| # | 边界 | 具体表现 | 影响 | 改法 / 状态 |
|---|---|---|---|---|
| 1 | 程序关闭时提醒不响 | 依赖进程内心跳 | 关机/退出期间错过 | Windows 计划任务开机自启 |
| 2 | ~~迟到 ≤10 分钟静默跳过~~ | 已改为启动时标"刚到点"并补发 | — | **已解决**（`_catch_up`） |
| 3 | ~~换说法召回不到~~ | 已上 embedding + RRF；"那个证的事"实测 0.11 排第一 | — | **已解决** |
| 4 | 语义检索仍可能带噪声 | 已加语义门槛 + 近义去重 + 主题加权，top3 噪声 0.70→0.10；但仍是启发式，换个领域可能失手 | 上下文变长、模型被误导 | 扩语料复测；上千条后再上 rerank |
| 5 | 阈值是"本地标定值" | 0.10 来自 8~16 条小语料，0.80 门槛来自 10 问句评测 | 语料变大后可能偏松/偏紧 | 用 `memory_eval.py` 加自己的问句复核 |
| 6 | 向量补索引有延迟 | 后台线程按旧→新补，旧事件可能暂时只有关键词 | 新装/换模型初期召回偏弱 | 运行 `backfill_embeddings.py` 手动补完 |
| 7 | 向量缓存占内存 | 最近 1000 条 ×2048 float32 ≈ 8MB，另存中心化副本 | 内存多约 16MB | 上限可调；几千条后考虑分片 |
| 8 | 规则抽取仍会漏长尾表达 | 已修“过敏原取关键词前主体”“问句不写事实”“记一下/是不是前缀剥离”，但“我下周有考试，但还没复习”这类复合句仍可能抽歪 | 生僻说法记不住 | 改规则取短语，或异步模型抽取 |
| 9 | 已完成任务不能按标题改 | `find_by_title` 只查未完成 | "把那个再改回未完成"要先查编号 | 允许 `include_done`，或界面直接改 |
| 10 | 画像不能删除 | 没有 UI 入口 | 记错的事实会一直注入 | 加"画像"页 |
| 11 | 工具循环最多 4 轮 | 防死循环 | 超复杂任务可能被截断 | 调大上限 + 单轮超时 |
| 12 | 多用户/多设备不支持 | 单租户、本地库 | 换电脑要拷库 | HTTP + 账号 |
| 13 | token 是估算 | 中英混合不精确 | 预算判断有偏差 | 接 tokenizer 精确计数 |
| 14 | 对话与向量都依赖网络 | 对话走智谱；向量走 embedding 接口 | 断网不能聊；向量挂了自动退回关键词，本地功能仍可用 | 本地小模型兜底（成本高，暂不做） |
| 15 | MCP 只支持 stdio | 没有 HTTP/SSE 传输、OAuth、断线重连 | 只能接本机 server；远程服务要另做传输层 | 后续加 HTTP/SSE + 超时重连 |
| 16 | MCP 写入默认全关 | 全局 `MCP_ALLOW_WRITE=0`，server 还要 `allow_write=true` | 忘了开就一直拒绝，不会误写 | 按需开；每次仍会确认 |
| 17 | MCP 工具描述不完全可信 | 描述和返回来自外部 server | 恶意 server 可能诱导模型调用危险工具 | 只接可信 server；写工具逐次确认；不把返回当指令 |
| 18 | 语音依赖网络与音频设备 | edge-tts 需联网；SAPI 需声卡 | 断网首句慢；无设备时静音 | 失败只提示一次，不阻塞文字；可调 SAPI 兜底 |
| 19 | 语音输入先做 Vosk 离线小模型 | 没有唤醒词、没有说话人分离、真人麦克风端到端未复测 | 不联网也能说；准确率受环境影响 | 后续按实际识别质量决定换大模型或加云端口径 |
| 20 | 浏览器不执行 JS | SPA/需登录页面只拿到骨架 | 部分站点读不到正文 | 需要时引内核级渲染，但要重估体积与白名单 |
| 21 | 桌面点击依赖 `uiautomation` | 未安装时 `desktop_click` 明确不可用 | 只能开应用、置顶、截图，不能点控件 | 装上即可用；不提供坐标点击兜底 |
| 22 | 权限确认会打断多步写 | 连续写 3 个任务弹 3 次 | 手动操作变慢 | 可设 `APPROVAL_MODE=auto`，但等于放弃人工把关 |
| 23 | 打包未在干净机器验证 | 只在本机冒烟，依赖 conda 的 `Library\bin` | 换机器可能缺 VC 运行库 | 拷到无 Python 的 Windows 上跑 `--selftest` |
| 24 | 打包未签名 | SmartScreen 提示未知发布者 | 首次运行需手动放行 | 代码签名证书 |
| 25 | 例程 60 秒 tick、关程序不跑 | 触发误差 ≤60 秒；退出期间不触发 | 无人值守场景不适用 | 计划任务/常驻服务 |
| 26 | 技能/插件不执行代码 | 插件只校验清单 | 扩展能力实际仍靠 MCP | 需要时加沙箱进程 |

---

## 变更记录

| 日期 | 变更 |
|---|---|
| 2026-11-25 | 初版（六条决策的简版） |
| 2026-11-25 | 重写为详细版：每个决策补场景、两种做法流程、函数卡片（归属/参数/返回/误用后果）、实例数据、参数表、验证命令与已知边界 |
| 2026-11-25 | 决策 1 改为 embedding 实测版：写入 2048 维向量、中心化余弦、向量+关键词 RRF、后台补索引、失败降级；同步参数表与边界 |
| 2026-11-25 | 新增决策 7：模型只报喜不落地时，意图锁定 + 结果核对 + 丢历史重试；补参数与被误伤场景的修正记录 |
| 2026-11-26 | 决策 2、4 由 Wen 授权 Andy 决定：两项均保持现状，补记理由与升级触发条件 |
| 2026-11-26 | 新增决策 8（stdio MCP 客户端 + 权限门）与决策 9（edge-tts + SAPI 兜底）；决策 5 标注“MCP 已接 stdio、HTTP 仍未做” |
| 2026-11-27 | 决策 9 修订：语种与音色从“八档绑定”拆成 `language_mode` / `voice_mode` 两个独立设置，默认音色跟随语种，跨语言组合提示但不阻止；补旧设置迁移与解绑测试 |
| 2026-11-29 | 新增决策 12～16：五级权限闸门 + 脱敏审计、浏览器/桌面白名单、四 provider 与一次性兜底、例程预览与安静时段、路径解耦 + 能力目录 + 打包收全 DLL；附录 A 补 15 个参数，附录 B 补 10 个入口，附录 D 补 7 条边界 |
