# 榕桥社区展馆纸卡导览服务

布展员封存馆图，场务按当天必到点编排并验收公用牌，志愿者签发纸卡，访客逐站报到，闭馆员凭原卡和实走记录签册。下一班可在服务重开后领取原册。

## 运行

需要 Python 3.11 标准库。在项目根目录执行以下命令。数据库路径由值班员指定，首次启动建表。再次启动保留已有馆图、路线、场次、原卡及闭馆册。

```sh
python3 -B -m routes.http_service --db gallery.sqlite3 --port 8765
```

服务监听 `127.0.0.1`。启动首行报告实际监听地址，`--port 0` 可由系统分配端口。请求使用 UTF-8 JSON 对象，成功返回 200，业务错误返回 JSON `error`，部分错误另带可办理信息。

```sh
python3 -B check_project.py
python3 -B -m tests.test_day
```

第一条是完整回归入口，由运行平台物化。第二条在临时库中演练一天工作并输出实际请求结果。演练用 `samples/gallery.json` 的手算路线 `S → J → A → T → C → X` 和装牌 `J-public → A`，检查错误转向、欠走、实际离场和跨进程复领。`samples/forks.json` 提供两种牌位能力的普通开馆输入。

## 请求

| 请求 | JSON 输入 | 成功结果 | 业务拒绝 |
| --- | --- | --- | --- |
| `POST /layouts/freeze` | `nodes` 为节点号数组，`passages` 为 `{id, source, target, open}` 数组，`sign_positions` 为 `{id, node, capacity}` 数组 | `edition_id` 和归一化馆图 | 节点、边引用、开放标记或牌位无效返回 400 |
| `POST /routes` | `edition_id`, `entry`, `stops`, `exit` | `route_id`, `edition_id`, `entry`, `stops`, `exit`, `path`, `steps`, `sign_order` | 未知版 404，路线不能兑现 409 |
| `POST /open` | `route_id`, `installed_signs` | `session_id`, `route_id`, `installed_signs` | 未知路线 404，实装缺项、重复或不符 409 |
| `POST /cards/issue` | `session_id`, `request_id`，可省略 `batch`，其默认值为 `default` | `card_id`, `request_id`, `session_id`, `batch`, `commitment`, `body` | 无首发资格、批次不可领或原请求改参 409 |
| `POST /visits/step` | `card_id`, `next` | `card_id`, `position`, `seq`, `visited_stops`, `next`, `departed` | 未知卡 404，方向不符或已离场 409 |
| `POST /close` | `session_id` | `report_id`, `session_id`, `route_id`, `cards` | 未知场次 404，尚有欠走 409 并返回 `pending_cards` |
| `GET /reports/{id}` | 路径中的册号 | 原冻结册 | 未知册号 404 |

试用翻牌的 `turnout` 参数、岔口台请求和支路首站报到见 `TURNOUT.md`。

节点号、边号、牌位号和请求号使用非空可打印字符串，不带首尾空白。每条边须明确填 JSON 布尔值 `open`。牌位能力为 `single` 或 `dual`。本服务开馆只验收公用牌。安装单和实装数组的每项均为 `{sign_id, next}`。成功验收产生独立场次。每场以自己的验收牌面为准。

编排沿冻结图的开放有向边。每过一条边计一步，逐段选最少步数，同步数时取完整节点序列字典序最先的一条。归并时只写一次共享段端点。空 `stops` 表示直达，入口参与到站核对。相邻同名必到点可在同次到达连续满足。无牌处须只有一个开放后继，有牌处须有唯一公用方向。逐段选定的路线若出现矛盾箭头或提前来到出口，编排返回 409。入口即出口且入口已满足全部承诺时可以零步离场。

卡的 `commitment` 是签发时的完整固定路线。请求号在数据库内全局唯一，同号同场同批复领原件，闭馆后也可复领。成功步进的 `seq` 从 1 开始。出口步进的 `next` 为 `null`，零步路线在首次签卡时登记序号为 0 的离场。闭馆册每项包括 `card` 原件、`walk` 节点序列、`steps` 实走明细、`visited_stops` 和 `departure`。正在行进及尚未迈出首步的已发卡都会阻挡闭馆。闭馆后按同场重办或按册号领取均返回原册。
