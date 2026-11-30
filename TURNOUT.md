# 试用翻牌办理字段

现场记录三种不同的事情。预备号表示当时给出的指向，起步执表示持卡人确实离开岔口，到站回执表示馆务已收到支路首站的实际到达。普通场按 README.md 办理。

## 开馆和到岔口

`POST /open` 增加可省略的 `turnout`，值为 `{sign_id, alternate, merge}`，依次为试用牌号、翻牌后的下一站及汇合站。试用牌须是固定路线从入口走出后、离场前所经过的实装公用牌。两向首站须不同。两向均从该牌所在岔口出发，沿冻结开放边和其余实装指引到达 `merge`。汇合前的中途站不得是原卡必到点、出口或本岔口。汇合站可为必到点或出口。不能兑现时报 409，不开出该试用场。成功响应除原字段外，增加 `turnout`，其中含 `session_id`、`sign_id`、`junction`、`initial`、`alternate`、`merge`。`initial` 是验收时的箭头所指。

值班员将开馆响应中的 `turnout` 原件提交给岔口台 `POST /junction/install`，请求形如 `{"turnout": {...}}`。成功响应返回该 `turnout` 和 `policy`。相同原件重复装妥仍返回原响应，同一场次装入不同件返回 409。现场装妥后能独立承办该场。馆务与岔口台属于同一展馆的可信操作环境，工作人员转交两台出具的原件。

试用卡实际走到岔口时，原 `POST /visits/step` 的响应仍报实际位置、步序与必到点进度。此时 `next` 为 `null`、`departed` 为 `false`，另给 `junction_visit` 到岔口单，含 `session_id`、`card_id` 和本次到岔口的 `seq`。工作人员携该单去岔口台。领号、起步和翻牌均不代填馆务的到站。

## 现场办理

请求与回执都是 UTF-8 JSON。`ticket_id` 和 `request_id` 分别为岔口台内唯一的预备号和翻牌操作号，采用普通请求号的字符串规则。

| 请求 | JSON 或查询参数 | 成功响应 |
| --- | --- | --- |
| `POST /junction/prepare` | `{ticket_id, junction_visit}` | `{ticket_id, junction_visit, next, policy}`，其中 `next` 为领号时方向 |
| `POST /junction/start` | `{ticket_id, next}`，`next` 为实际起步的去向 | 起步原执 `{start_id, junction_visit, next}`，`start_id` 取该预备号 |
| `POST /junction/abandon` | `{ticket_id}` | `{ticket_id, status}`，`status` 为 `abandoned` |
| `POST /junction/flip` | `{session_id, request_id}` | `{session_id, request_id, next, policy}`，`next` 为翻成后的方向 |
| `GET /junction/start?start_id=...` | 预备号也是该次起步原执的查询号 | 已起步时返回同一原执 |

每场至多翻成一次。全服务采用同一种 `policy`，`honor_preparation` 表示未办旧预备号都已起步或放弃才可翻牌，尚有未用号时报 202，条件满足后原操作号可续办。`expire_preparation` 表示翻牌令尚未起步的旧向预备号失格。已经起步的旧向原执在两种口径下均可查询和报到。实起步和放弃互斥，同一次到岔口至多签出一份起步原执。放弃或失格后仍可凭原到岔口单另领预备号并按有效指向起步。

已受理的请求按原号同参续办或复领，第一份成功响应保持原样。改参、相反的办理结果、翻成后另号再翻、拿已放弃或失格的旧号首次起步均返回 409。起步查询对尚有资格但未起步的号返回 202，对已放弃或已失格的号返回 409，对未知号返回 404。使用 HTTP 查询参数时对号做 URL 编码。

## 支路首站报到

离开岔口的馆务报站用 `POST /visits/step`，在原 `card_id` 和 `next` 外携带 `start_id`，指明本次起步原执。馆务凭可核实的起步原执核对场次、卡号、当前到岔口步序和去向，成功时返回原步进格式并推进一次。缺号的普通步进返回 409。暂无法核实起步原执时返回 202。现场确认失格、原执错配或已成功的起步执以不同参数报站返回 409。待查或拒绝均不推进实走。已成功的同参报站重投可直接取第一次的到站响应，即使该卡又走了几站、已经离场或岔口台暂不可达。翻牌回报无需交给馆务。后续站沿原入口办理，闭馆按实际走览和出口记录签册。

## 样例

用 `samples/gallery.json` 封图并编排。随原实装 `J-public → A` 开馆，增加 `{"sign_id":"J-public","alternate":"B","merge":"T"}`。装妥后，发两张原卡，分别确认到 J。甲领 A 的方向并实起步，将其 A 到站请求暂留。场务在岔口翻向 B，乙领 B 的方向并实起步。馆务先收乙的 B，再收甲的 A，两笔均到站。两卡各报 T、C、X 后，册中分别是 `S,J,A,T,C,X` 和 `S,J,B,T,C,X`，两卡必到点均为 `T,C`。现场装妥且已取两张到岔口单后，馆务可在上述现场办理期间停机。

另开一场，让甲只领 A 预备号，丙已向 A 实起步并尚未到站，再请求翻牌。保护预备号的口径此时待办，甲放弃或起步后按原号可翻成。翻牌停用口径此时翻成，甲的旧号不得首次起步。丙的 A 原执在两种口径下均可延后报到。用 `merge=C` 试办同一组支路时，T 落在汇合前，开馆应拒绝。

## 本工程实现

- 现场办理由 `junction/` 承载，与馆务共用同一数据库；`python3 -B -m junction.http_desk --db gallery.sqlite3 --port 8766` 单独启动岔口台，可在馆务停机期间继续办理装牌、领号、起步、放弃和翻牌。
- `policy` 由本场馆在首次建库时固定，两种口径可通过启动参数选择：`python3 -B -m routes.http_service --db ... --policy honor_preparation`（或 `expire_preparation`）。默认 `honor_preparation`。取值存于同一库的 `service_settings`，之后各台沿用，全服务只有一种口径。
- `turnout` 的原始件以 `turnout_issues` 记录，装妥件以 `turnout_installs` 记录，二者须一致；测试覆盖开馆输出、两向报到、跨进程停机、两种口径与拒绝路径（`tests/test_turnout.py`、`tests/test_turnout_desks.py`、`tests/test_turnout_policy.py`）。

## 既有本地夹具

馆务沿用原启动入口。样例夹具可以让原馆务服务停机或重开，以复演现场独立办理。

`tests.local_services.running_api` 和 `tests.request_fixture.DeferredPost` 可作为启停和暂扣请求的演练工具。`python3 -B check_project.py` 运行原回归，`python3 -B -m tests.local_services` 检查已有本地服务夹具。
