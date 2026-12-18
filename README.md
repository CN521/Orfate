# Orfate System

本仓库按技术手册卷 4 §1.2 拆分应用目录。阶段 A2 的五类进程使用同一个镜像，通过启动命令区分。

## 本地验证

```powershell
python -m pip install -r requirements.txt pytest==9.2.0 httpx==0.28.1 ruff==0.17.6
python -m ruff check app tests tools alembic
python -m ruff format --check app tests tools alembic
python -m pytest -q
python tools/check_vendor.py
docker build -t orfate:local .
docker run --rm -p 127.0.0.1:8000:8000 orfate:local
```

访问 `http://127.0.0.1:8000/healthz`，预期返回 `{"status":"ok"}`。

## 进程与配置

| 进程 | 启动命令 | 部署入口 |
|---|---|---|
| 店铺 API | `python -m uvicorn app.storefront:app --host 0.0.0.0 --port 8000` | 由部署层按手册限制 |
| 管理 API | `python -m uvicorn app.admin:app --host 0.0.0.0 --port 8000` | 专用网络 |
| 录入 API | `python -m uvicorn app.intake:app --host 0.0.0.0 --port 8000` | 专用网络 |
| Worker | `python -m celery -A app.tasks worker --loglevel=INFO` | 无入站端口 |
| Beat | `python -m celery -A app.tasks beat --loglevel=INFO --schedule=/tmp/orfate-beat` | 无入站端口，部署时固定一个实例 |

三类 API 的 `/healthz` 仅报告进程是否响应。用 Docker 启动 worker、beat 时使用 `--no-healthcheck` 覆盖镜像的 HTTP 检查，并在部署层检查进程状态。

Worker 和 beat 从环境变量读取 `ORFATE_CELERY_BROKER_URL`。本地地址示例见 `.env.example`。AWS 部署时由运行环境通过服务身份从受管密钥服务注入所需连接配置，镜像中不存放凭证。

## 数据库迁移

按卷 4 §3.2–3.4，初始迁移创建 78 张表，覆盖两期功能。首次准备新库时，由有建角色权限的数据库负责人在目标库执行 `psql -v ON_ERROR_STOP=1 -f tools/bootstrap_db_roles.sql`。六个角色的认证由部署环境配置。随后以 `role_migrate` 通过 `ORFATE_DATABASE_URL` 设置连接，执行 `python -m alembic upgrade head`。迁移包含角色授权，后续新增表由各自迁移明确授权。

只追加表的触发器拒绝更新、删除与清空。色号测量值冻结，软删除或恢复须带版本更新。店铺账号对 `settings` 整表无读取权限，通过 `promo_rules.public_settings` 读取公开配置。订单收件地址、增值服务填表及可能含个人数据的 Shopify 镜像以密文保存。审计快照等 JSON 字段由后续服务层按手册写入和脱敏。

CI 使用临时 PostgreSQL 16 实例执行迁移和权限测试。要运行同一组本地集成测试，给 `ORFATE_TEST_POSTGRES_PORT` 设置本机一次性 PostgreSQL 实例的端口，并预建空库。`ORFATE_TEST_DATABASE` 未设置时默认为 `orfate_a3_test`，可指定只含字母、数字及下划线的独立库名，例如 `orfate_a3_test_wo19_codex`（建议 `orfate_a3_test_<wo>_<executor>`）。每次运行使用全新空库及独立 Redis 端口。测试用本地 `postgres` 用户初始化角色，并以独立角色实际连接校验权限。

## A4 核心机制

- 按卷 4 §12.2，`app.core.crypto` 用 AES-256-GCM 加密，将表、字段和记录编号绑定到密文。由运行环境提供主密钥和数据密钥查询接口。轮换时保留旧密钥编号供现有数据解密，HMAC 使用单独生成的密钥。
- 按卷 4 §13，`ServiceLayer.transaction` 在同一 PostgreSQL 事务内写业务值、变更历史和加密快照。默认查询过滤软删除记录，撤销支持操作编号或批次编号，并校验当前版本。外部影响随撤销记录保留，Shopify 联动在阶段 C 接入。
- 紧急停止以数据库为准，Redis 保存状态副本。持有数据库权限的进程通过数据库检查受控操作。只读缓存的进程在状态缺失或 Redis 无法访问时按已停止处理。
- 按卷 5 §3.4，`ApprovalService` 提供规则匹配、审批、取消、预约执行、加急和冻结状态管理。迁移 `0002` 为审批增加 `approved_at`、`execute_after`、`held_reason` 和 `reminders_sent`。账号冻结和解冻的内部操作键为 `staff.freeze`、`staff.unfreeze`。
- Celery 注册了到期审批和提醒任务 `app.tasks.approval_jobs`，通过 `configure_approval_jobs` 接入 worker 的服务实例。实际业务执行器、硬件认证、会话和专用网络设备的撤销由相应阶段接入。
- 完整本地集成测试另需启动一次性 Redis，并设置 `ORFATE_TEST_REDIS_PORT`。CI 已配置临时 PostgreSQL 与 Redis。

## A5 Shopify 请求入口

- `GET /proxy/v1/ping` 验证 App Proxy 签名、店铺域名和 300 秒时间窗。后续店铺接口通过 `proxy_identity` 取得已签名的客户编号，空值代表访客。[Shopify App Proxy 签名示例](https://shopify.dev/docs/apps/build/online-store/app-proxies/authenticate-app-proxies)
- `POST /webhooks/shopify` 对原始请求字节计算 HMAC，并按 `X-Shopify-Webhook-Id` 去重。投递成功后返回 200。队列不可用时返回 503，保留待投递行供 Shopify 重试。Shopify 将 `X-Shopify-Event-Id` 用于关联同一次商家操作触发的多条投递。[Shopify Webhook 校验与去重](https://shopify.dev/docs/apps/build/webhooks/verify-deliveries)
- 签名验证后从正文抽取已支持主题的资源编号。数据库保留投递编号、事件编号、主题、资源编号及处理状态。原始正文在请求结束后丢弃。C1 Worker 按资源编号向 Shopify 查询最新状态。Shopify App Store 分发要求配置 `customers/data_request`、`customers/redact`、`shop/redact` 三项合规订阅。[Shopify 订阅文档](https://shopify.dev/docs/apps/build/webhooks/subscribe)
- 本地配置项见 `.env.example`。店铺入口和 Worker 分别使用 `role_storefront` 与 `role_worker` 的数据库连接，签名密钥由运行环境注入。测试使用 Shopify 公开示例与 SDK 测试夹具。[Shopify SDK Webhook 测试](https://github.com/Shopify/shopify-app-js/blob/main/packages/apps/shopify-api/lib/webhooks/__tests__/validate.test.ts)

## B1 算法适配

- 适配层只校验输入、映射键名和调用参考实现。启动核对需求引擎 v1.3.0、Python 断言和三份颜色参数的 SHA-256。默认使用镜像里的 `vendor/`；`ORFATE_ENGINE_DIR` 可指定相同版本的受保护目录。
- 三类 API 在启动时各预热一个计算子进程。业务调用通过 `request.app.state.algorithm_pool.run_async(...)` 执行。每次计算限时两秒，超时终止该进程后重试一次。每个计算子进程内复用一个 `ColorModel`。
- `read_library()` 从同一 PostgreSQL 快照读取库与物料归属。缓存按各条记录与当前修订的版本指纹更新。配件 `dimension_refs` 以维度为键，值为 `[[引用编号, 比例]]`；颜色引用色号编号，其余维度引用标签编号。产品重新计算时记录所用库与代码版本。
- `public_projection` 仅投影卷 2 §1.4 的客户展示字段，推荐中只保留分区和作品编码。档案授权、完整结果加密落库和实际店铺接口在各业务阶段接入。
- 颜色构成规范 v1.4.3 沿用封存的计算和参数。颜色适配保留全精度构成及审计信息。新批次抽检阈值默认 5，可单独配置；色号建立时的色差提醒保持冻结参数。
- 在仓库根运行 `python -m tools.verify_reference` 可运行两套原版验收程序，CI 使用相同命令。产品构成参考包 v1.1.2 的默认模式要求两位小数存储值与报错文字全等，仅 `full`、`untruncated`、`base` 中的浮点数按 `10⁻¹²` 绝对或相对容差比较。服务器与同机直接调用参考代码的对照仍要求逐位一致。固定的 AVX-512 验证机可设置 `ORFATE_STRICT_FLOAT=1` 和 `OPENBLAS_NUM_THREADS=1` 另跑严格模式。
- v1.1.2 接入后，Windows 和 Linux 应用镜像均通过需求引擎 311 条和产品构成 27 项默认验收，包括原待处理的 Q1、Q2。

## B2 管理工具

- 先迁移到 `0003`。管理 API 使用 `role_admin` 的 PostgreSQL 连接及独立的 32 字节 MFA 存储密钥，环境变量见 [.env.example](.env.example)。`ORFATE_ADMIN_ORIGIN` 应与浏览器地址完全一致，包含端口且末尾无斜线。生产使用私有 HTTPS 域名。
- 有账号管理授权的人员先建立有效的 `staff` 记录，然后运行 `python -m tools.bootstrap_admin_password <账号>` 交互设置初始密码。密码至少 12 个字符。首次登录完成两步验证。超级管理员使用 WebAuthn，其他账号可使用 WebAuthn 或 TOTP。会话最长 8 小时，闲置 30 分钟失效。撤销、处理告警和紧急停止均需要重新验证。
- 从 `frontend/admin` 运行 `npm ci` 和 `npm run build`，再从仓库启动管理 API，访问 `http://localhost:8000/`。前端开发时可使用 `npm run dev`，将源地址改为 `http://localhost:5173` 后重启管理 API。镜像构建包含前端产物。
- 首页读取待本人审批记录、告警和备份状态，侧栏与编号搜索按模块权限过滤。模块权限使用 `module.<模块>:read` 与 `module.<模块>:write`，编辑包含读取。管理员须另有 `system.emergency_stop` 才能停机，超级管理员可直接发起并确认。账号、权限与审批操作界面属于 B3。业务待办在对应模块上线前显示占位。
- 撤销预览显示记录及版本冲突，执行沿用 A4 核心事务。实际撤销、处理告警和紧急停止需要配置快照密钥，并由部署环境注入相应数据库及 Redis 连接。AWS 配置和待验收范围见 [AWS 运维说明](infra/aws/README.md)。

## B3 账号、权限与审批

- 迁移 `0004` 后，管理工具提供账号、组织树、权限模板、审批规则、审批中心和超级管理员操作日志。创建账号后沿用 B2 的初始密码设置命令。预置设计、运营、采购、客服及财务五套只读起始模板，由管理人员选择是否套用。
- 模板编辑须经两位超级管理员批准。模板更新后可选择单个账号同步模块权限。模板中的字段组和敏感操作为授予建议，需要在账号详情中单独申请审批。直属主管只能授予自己持有的权限。服务器负责字段组投影和出生信息遮挡，业务页面随对应阶段接入。
- 审批中心显示待我审批、我发起的、可见历史记录、规则来源、预约时间与冷静期。支持冻结和解冻超级管理员、提交规则与模板变更、授予字段或敏感权限、申请解除紧急停止。加急执行需要第三位超级管理员及已验证的硬件安全密钥。Worker 每 30 秒处理到期执行、提醒与 72 小时未批准的作废。
- 本地冻结立即失效该账号的管理会话并清理管理工具登记的设备。专用网络设备吊销、真实硬件证明以及 AWS Worker 的到期执行需在测试环境接通并验收。系统回退、主密钥轮换及超级管理员正式任免的执行器仍待各自流程接入。

## B4 四个库与采购

- 迁移 `0005`。从「配件库」进入色号、标签、配件设计与库存、预设。色号只能由录入身份创建。标签和预设每次保存保留独立版本。标签和配件可查看引用它们的作品及过期状态。作品批量重算在 B6 接入。
- 采购模块覆盖供应商、采购单、部分到货及成品直入库。每次收货用独立请求编号，事务内同时更新订单实收数、生成批次并追加库存流水。物料批次继承采购单价，生产和样品分开计量。成品变更记入库存账并标记待 Shopify 同步。
- 进价、币种和供应商资料受字段组权限约束。供应商联系方式另用独立数据密钥加密，受权查看时写访问日志。首页与通知中心显示低库存提醒。抽检用入库时复制的原始 XYZ 样本，默认阈值 5，超阈值只提示。定期抽检提醒默认关闭。
- 目前库的结构数据用 JSON 编辑并在保存前对比。照片与附件以已有媒体记录编号关联。B5 支持上传录入参考图及为待测色批次关联新色号。管理工具图片预览和 Shopify 实际库存同步随对应阶段接入。

## B5 本地录入工具

- 从仓库根运行 `python -m pip install -r intake/requirements.txt`，然后运行 `python -m intake.local`，访问 `http://127.0.0.1:8765/`。默认在 `intake/workspace/input` 查找 RAW 或参考图，在 `intake/workspace/drafts` 保存草稿。可用 `ORFATE_LOCAL_INTAKE_DIR` 指定本机工作目录。
- 以 Y=100 标度录入色卡参考 XYZ，并在 RAW 参考图上确定归一化色块和样品矩形。程序用 16 位线性解码、三通道矩阵拟合和留一验证。色卡拟合默认采用最大 CAM16-UCS 色差 5，可通过 `ORFATE_CHART_MAX_DELTA_E` 配置。填写 1–3 层基本色后可预览构成。RAW 与 TIFF 保留在本机，上传只包含测量值、填写层次和重新编码的参考 JPEG。
- 运行环境迁移到 `0006`。管理工具使用本人帐号和新鲜两步验证签发一小时录入令牌，有效权限为 `intake.submit`。将令牌粘贴到本地界面，`ORFATE_INTAKE_URL` 指向专用网络内的 HTTPS 录入服务。界面不会把令牌写进草稿。
- 支持色号与配件资料整批提交。新色号可选填待测色物料批次编号，入库后批次可用这组样本抽检。预览逐项校验并显示出错行，提交重新校验并在单个事务内写记录和快照，重复提交同一批返回原回执。颜色结果在本地和服务器预览间逐项比较。单件实拍图发布见 C4。实拍 RAW 色卡及 AWS 私有暂存仍需用测试环境验收。

## B6 产品构成工作台

- 有「产品构成工作台」权限的账号可从待录构成作品进入。选现有作品、逐项编辑部件，或为预设的每个部件位选择兼容配件并复制。按面积或按颗数预填，沿用物料规格或填写尺寸，锁定的手填占比会保留。
- 所有构成、用料清单与覆盖率由服务器调用封存参考代码计算。设计预检使用版本 1.3.0 的 10,000 人模拟客群，分别显示本命与当期被排除、零符合、看不到和排除主因行。启用产品层截断时同时显示截断前统计。真实客群还没有接入的数据来源，界面仅显示模拟结果。
- 保存前展示新旧构成。每次保存新增一个构成版本，并记录库引用、部件版本、预设版本、占比依据、截断前构成及用料清单。过期引用需选择作品预览后重算，每批最多 20 件。整批在同一事务保存，可以从「最近操作」撤销，历史构成版本仍保留。
- 本地验收使用测试作品。B6 沿用迁移 0006，C1 接入 Shopify 镜像。

## C1 Shopify 适配层

- 迁移 `0007`。Admin GraphQL 固定到 `2026-10`，按查询成本和恢复速率调度请求。可重试错误最多尝试五次。库存增减和盘点分别使用原生幂等键，盘点附上读取时的原数量。[库存增减](https://shopify.dev/docs/api/admin-graphql/2026-10/mutations/inventoryAdjustQuantities) [库存盘点](https://shopify.dev/docs/api/admin-graphql/2026-10/mutations/inventorySetQuantities) [查询成本](https://shopify.dev/docs/api/usage/limits)
- Worker 按队列顺序写入。紧急停止期间冻结写入，超过默认 20 件商品的批次进入「系统」待确认。商品、规格和图片进入镜像，原件归档到私有对象存储。SKU 和商品编码通过队列刷入 Shopify。客户关联仅写 `orfate.customer_id`，邮箱和营销同意镜像加密保存。当前商品价格接入使用 USD。
- 每小时第 12 分钟回查过去两小时的商品和客户，并核对已知规格库存。每天 09:42 UTC 进行全量比对及图片归档。Webhook 与对账共同检测价格、商品状态、发布渠道状态、库存和折扣的越界改动。「系统」可查对账结果、确认熔断批次及记录告警处理原因。对越界创建的支持类型折扣可排队停用，恢复已有折扣的完整规则随促销写入接入。
- 本地验证使用模拟 Shopify API、临时 PostgreSQL 和 Redis。启用实际订阅及 AWS 参数见 [AWS 部署说明](infra/aws/README.md)。开发店按技术手册卷 4 §6.10 验收后再启用正式店。

## C2 商品模块

- 管理工具「商品」展示 Shopify 内容、构成状态、展示属性名称、各规格价格与可售数量、成品批次、越界记录和变更历史。详情页可打开构成工作台。销售数据与促销分区随各自模块接入。
- 未录构成且未标记无属性的商品无法上架。上架写入商品状态及在线商店渠道，下架先从渠道撤下再改为草稿。使用 `ORFATE_SHOPIFY_PUBLICATION_ID` 配置对应渠道。
- 改价保护取同一规格仍在库的成品批次最高成本。缺成本须二次确认，批量改价默认由另一位超级管理员审批。审批执行和 Worker 发往 Shopify 前均重新检查毛利。成本或规则变化挡住写入时可以从商品详情重新预览并提交。
- `settings.catalog.minimum_margin_pct` 默认使用 0%，正式毛利底线可按业务设置。 `settings.catalog.display_attribute_minimum` 默认 10%，相同份额按木、火、土、金、水排序。展示属性仅输出名称。

## C3 库存与生产

- 迁移 `0008`。管理工具「库存与生产」展示成品规格的 Orfate 与 Shopify 可售量、成品批次、作品编号、库存流水及盘点记录。配件分生产和样品两个库位，可查看预留与扣除预留后的可用量。调拨在同一事务记两笔等量流水，样品损耗可单列为设计费用。
- 生产入库读取现行构成中的物料与单件用量。用料缺失时须填写实际用料并确认。扣料按批次收货先后执行，成品批次、作品编号、数量历史和 Shopify 增量写入同一事务。首批按全局连续 `OF-00000001` 格式分配，编号配置在 C4 接入。单件生产成本允许稍后按权限补填。
- 生产入库、成品调整与盘点要求先配置 `ORFATE_SHOPIFY_LOCATION_ID` 并完成该仓位库存镜像。盘点携带 Shopify 原数量，Worker 确认写入后才更新本地可售量及流水。原量已变更时需刷新并重新盘点。盘点记的是可售量，成品批次的实物数量可单独调整。[Shopify 库存盘点](https://shopify.dev/docs/api/admin-graphql/2026-10/mutations/inventorySetQuantities)
- 已关联 Shopify 的新成品采购收货使用增量同步。旧收货的历史待同步流水保留，由对账确认后处理，避免重新加库存。

## C4 作品编号与单件实拍图

- 迁移 `0009`。超级管理员可在「作品编号与持有 → 编号设置」调整前缀、起始号和是否按款式分段。默认沿用 `OF-00000001` 的全局格式，已启用的序列继续接号。分段格式为「前缀－款式 ID－流水号」，起始号用于首次启用的序列。配置保存在 `settings` 的 `pieces.numbering`。
- 生产入库用行锁连续分配编号，作品默认进入 `allocated` 并绑定成品批次。绑卡、售出和持有等状态转换随订单履约接入。
- 在本地录入工具选择「单件实拍图」，可扫码、输入编号，或从以作品编号开头的照片文件名提取。每件作品可填写本批照片的拍摄时间，空白时记录提交时间。批次提交前会再次检查作品处于 `allocated` 状态。整批成功后，拥有作品模块权限的员工可在详情页查看私有照片。

## C5 撤销与 Shopify 联动

- 迁移 `0010`。从最近操作、商品变更历史或成品库存流水打开操作。撤销前先核对本地版本、原 Shopify 批次的同步结果和可反向写入的值，再填写原因并完成两步验证。联动撤销需要当前模块编辑权限，审批记录和采购收货凭证保留。
- 改价与上下架恢复写入前记录的 Shopify 价格、商品状态和渠道发布状态。Worker 在发出反向写入前检查本地目标和 Shopify 当前值。历史改价可使用原业务快照，缺少可信原状态的历史上下架需人工核对。
- 库存增减写入相反的增减量，并在本地追加冲销流水。这样可保留两次操作之间发生的 Shopify 成交。已有实拍图的生产批次须先人工核对作品。盘点经库存模块重新处理。[Shopify 库存增减](https://shopify.dev/docs/api/admin-graphql/2026-10/mutations/inventoryAdjustQuantities)
- 反向写入沿用紧急停止和批量熔断。操作详情显示队列状态和无法撤回的外部影响。开发店实际执行及 AWS 联调仍待完成。
- 库存生产、调整和盘点的 UUID 批次引用在审计记录中原样保留，供撤销和队列查询使用。旧记录中的批次引用若已脱敏，撤销前需人工核对。

## D1 Shopify 店铺主题

从仓库根目录执行以下命令。构建使用 Node.js 24，生成 ZIP 需要 Python。

```powershell
npm ci --prefix frontend/storefront
npm run build --prefix frontend/storefront
npm run check --prefix frontend/storefront
npm test --prefix frontend/storefront
npm run test:browser --prefix frontend/storefront
npm run preview:local --prefix frontend/storefront
npm run package --prefix frontend/storefront
```

- 本地预览监听 `127.0.0.1:4178`，使用真实主题模板和本地示例内容。浏览器测试使用 Chrome。主题包生成于 `frontend/storefront/dist/orfate-theme.zip`，示例内容和预览图留在本机。
- 主题编辑器可配置公告、导航、页脚、首页轮播及品牌内容。为对应网页分配 `about`、`our-world`、`how-it-works`、`faq` 或 `policy` 模板。正式照片、菜单及政策内容在 Shopify 后台配置。搜索使用 Shopify 的预测搜索和常规搜索。[JSON 模板](https://shopify.dev/docs/storefronts/themes/architecture/templates/json-templates) · [预测搜索](https://shopify.dev/docs/api/ajax/reference/predictive-search)
- 顾客可在页头切换 English／简体中文。本地预览使用 `/zh-cn/` 路径，主题使用 Shopify 的语言选择表单，并按当前语言生成站内链接。部署草稿后，在 Shopify 为测试市场启用简体中文，维护商品、菜单、品牌文案及政策的译文，并核对 Shopify 托管的登录和支付页面。测算解读正文由服务端内容配置提供。 [Shopify 语言选择](https://shopify.dev/docs/storefronts/themes/markets/multiple-currencies-languages) · [主题与结账译文](https://shopify.dev/docs/storefronts/themes/architecture/locales/storefront-locale-files)
- Journal 有标准、图集和访谈三种文章模板。可按需定义文章元字段 `orfate.subtitle`（单行文本）、`orfate.elements`（单行文本列表，值为 Wood、Fire、Earth、Metal 或 Water）和 `orfate.related_products`（商品引用列表）。
- 前端设计以项目目录中的 `Orfate_店铺预览_v2.7.5.html` 为参考。首页沿用轮播、品牌引言、横向作品、测算入口和品牌故事的顺序。商品卡片留出材质、促销和库存信息的位置。解读的构成条可展开五行释义，查验页使用三段卡码输入。
- 配色支持设备设置、浅色和深色。商品及合集应用服务器返回的五行配色。浏览器保存外观偏好，登录后偏好同步随 D6 接入。
- Orfate 请求封装见 `frontend/storefront/src/api.ts`。业务调用使用 `/apps/orfate/v1/`，写请求携带幂等键。同一次用户操作重试时复用原键。D2 接入实际顾客登录和签名身份。本地预览通过模拟路由展示。`Orfate v2.7.5` 已上传开发店并保留未发布状态。Edge 已核对首页测试商品卡片和测算表单。经临时 ngrok 隧道与真实 Shopify App Proxy，开发店已用自定义 User-Agent 验证访客城市查询、测算提交、结果回读及同键重试。重发返回同一测算编号，隔离库没有重复记录。[开发店验收记录](acceptance/F3-acceptance.md#卷-3--店铺-9) · [顾客登录](https://shopify.dev/docs/storefronts/themes/sign-in)

## D2 客户身份与资料

- 迁移 `0011`。客户身份来自通过现有 App Proxy 校验的 Shopify 客户编号。首次进入资料页自动建立客户，首次保存需填写称呼和自定义 ID。ID 为 3–20 位字母、数字、点或下划线，由数据库保证唯一。首次填写不计入额度，后续两个字段按 UTC 自然年分别最多修改 3 次。相同幂等键在 24 小时内可重放已成功提交的结果，不会重复扣次数。
- 账号接口默认关闭。用本地测试库跑完迁移，配置 `ORFATE_STOREFRONT_DATABASE_URL`，然后从仓库根目录在 API 终端启动。

```powershell
$env:ORFATE_SHOPIFY_SHOP_DOMAIN = 'orfate-preview.myshopify.com'
$env:ORFATE_SHOPIFY_APP_PROXY_SECRET = 'orfate-local-d2-fixture'
$env:ORFATE_STOREFRONT_ACCOUNTS_ENABLED = 'true'
python -m uvicorn app.storefront:app --host 127.0.0.1 --port 8182
```

在另一个终端启动店铺预览，打开 `http://127.0.0.1:4178/pages/account-details`。预览只连接本机 API，使用固定的模拟客户与以上测试签名密钥。

```powershell
$env:ORFATE_PREVIEW_API_PORT = '8182'
$env:ORFATE_PREVIEW_SIGNING_SECRET = 'orfate-local-d2-fixture'
npm run build --prefix frontend/storefront
npm run preview:local --prefix frontend/storefront
```

- 开发店联调先完成 [V10 身份核验](infra/aws/README.md#d2-开发店身份核验v10)。通过后启用账号接口，在 Shopify 创建页面、分配 `account-details` 模板，并在 Header 设置中选中该页面。邮箱、手机号及账户找回待 D31 服务接入。

## D3 测算与解读

- 迁移 `0012`。通过 App Proxy 签名进入地点搜索、测算、解读读取、认领及重测接口。测算调用封存需求引擎 v1.3.0，出生资料和完整输出加密保存，解读接口返回公开字段投影。访客编号为 4 组带校验位的随机字符，60 天到期，数据库保存带密钥的哈希。Worker 每天清理到期访客解读和过期幂等记录。
- 登录客户可新建最多 10 个档案，同名同日可查看、更新或另建。按 UTC 自然月每个档案可重测 3 次，信息未变不计算也不扣次数。关联或共享来源的资料不在本期开放重测。访客认领已有本人资料时须确认，并消耗一次重测。
- 本地沿用 D2 的 API 和预览启动方式，先对本地测试库执行迁移并启动 Redis。API 终端额外加入以下配置。密钥只用于本地测试库，同一测试库重启时复用原值。

```powershell
$env:ORFATE_STOREFRONT_READINGS_ENABLED = 'true'
$env:ORFATE_CELERY_BROKER_URL = 'redis://127.0.0.1:6379/0'
$env:ORFATE_LOCAL_READING_KEY = python -c "import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())"
```

浏览器打开 `http://127.0.0.1:4178/pages/reading`。在预览终端设 `ORFATE_PREVIEW_GUEST=true` 可测试访客，取消或设为 `false` 后重启预览可用 D2 的测试账户认领。在浏览器重新打开访客解读时，填写解读链接和代码。链接只包含解读编号。Shopify 中建立句柄为 `reading` 的页面即可在 Orfate 草稿中预览测算表单。该句柄使用默认模板或显式分配的 `reading` 模板时，均渲染同一测算表单。

- 选择美国、英国、香港或中国可体验本地地点样例。纽约和北京支持常见别名，北京可测试区县选择。出生信息只留在本地服务与测试库。真实地点服务待 D30 选型，邮件发送待 D31。真实店联调需验收 App Proxy 身份、幂等与访客代码请求头，并接入正式密钥。作品推荐和定制分别随对应阶段接入。

## D4 AI 解读

- 迁移 `0013`。新的测算结果在同一事务写入解读生成任务。Worker 按版本取得提示词，并只解密卷 4 §10.2 允许给模型的数据。调用记录保存用途、服务商、模型、文案版本、字段名称、耗时和状态。
- 店铺结果页每秒从 `/apps/orfate/v1/readings/{id}/text` 轮询正文。`after` 按 Unicode 字符计数，正文被兜底或重试替换时按 `generation` 重置。访客和登录客户沿用 D3 的解读访问权限。生成超时或失败时显示对应的预写文案，回看直接读取已保存正文。超时默认 30 秒，可通过 API 与管理端的 `ORFATE_AI_TIMEOUT_SECONDS` 调整（1–300 秒）。Shopify App Proxy 的流式转发仍待开发店验证。[Shopify App Proxy](https://shopify.dev/docs/apps/build/online-store/app-proxies)
- 管理工具「系统 → AI 接口与提示词版本」可保存独立版本、启用或回退、查阅调用记录，并对实际生成失败的解读重试一次。变更沿用管理工具的权限、操作原因、两步验证及变更历史。启用新版只影响之后新建的解读，重试沿用原版本。
- 本地使用确定性的正文样例，API 和 Worker 都设 `ORFATE_LOCAL_AI_ENABLED=true` 并使用同一个 D3 本地密钥。Worker 另设 `ORFATE_WORKER_DATABASE_URL` 和与 API 相同的 Redis 连接。从仓库根运行 `python -m celery -A app.tasks worker --pool=solo --loglevel=INFO`。若要测试消息漏投后的补偿，从另一终端运行 `python -m celery -A app.tasks beat --loglevel=INFO`。生产模型、隐私和留存条款以及正文草稿定稿仍待确认。

## D5 商品列表、详情与搜索

- 迁移 `0014`。服务器按相同符合度分组排列推荐商品，按分区应用价格或销量排序，再筛选。主题按屏幕列数分页，切换档案时折叠其他商品。列表和搜索卡片只显示展示属性和正向推荐标记。搜索保留 Shopify 原生相关度顺序。
- 商品页使用 Shopify 原生图库数据、变体、价格和加袋表单，并可读取展示属性、促销、收藏和已持有标记。收藏和到货登记写入本地数据库，实际通知随 D31 接入，购物袋中的档案绑定和履约随 E 阶段接入。[Shopify 商品模板](https://shopify.dev/docs/storefronts/themes/architecture/templates/product)
- 本地沿用 D2–D3 的 API、签名预览和 Redis。先对本地测试库执行 `alembic upgrade head`，再用临时测试库的数据库所有者连接串初始化六件合成样品。五件各覆盖一种主导五行，另有一件无属性样品。已有三件样品的本地库可重跑同一命令补齐，随后启动或重启预览进程。数据库造数与主题预览共用同一份样品清单。[预览样品](frontend/storefront/preview/catalog.json)

```powershell
$env:ORFATE_PREVIEW_CATALOG_DATABASE_URL = 'postgresql://postgres@127.0.0.1:5432/orfate_preview'
python tools/seed_catalog_preview.py
$env:ORFATE_STOREFRONT_CATALOG_ENABLED = 'true'
python -m uvicorn app.storefront:app --host 127.0.0.1 --port 8182
```

- 预览入口为 `http://127.0.0.1:4178/collections/all`、`/products/stone-study` 和 `/search?q=study`。从「Discover my elements」保存一份模拟解读即可体验个性化模式。
- Shopify 商品编码读取 `orfate.product_code`。四种浏览模式在全部商品集合启用，为指定集合填写 `orfate.category_name` 后按同名品类展示。材质、系列分别来自 `material:`、`series:` 标签。促销读取已启用规则的公开 `product_codes`、`title`、`condition`、`starts_at` 和 `ends_at`。系统推荐目前用有货、上新时间、商品编码兜底。系统告警可提示无效构成或未知排序配置。开发店真实商品资料、促销及客服 URL 在联调时核对。

## D6 我的主页

- 迁移 `0015`。在本地测试库运行 `alembic upgrade head`，沿用 D2–D3 的 API、Redis 和签名预览启动方式，打开 `http://127.0.0.1:4178/pages/my-home`。初次进入先完成称呼和自定义 ID，保存后返回主页。
- 本人档案展示四柱、需求概览和剩余重测次数。亲友档案可修改备注、关系、分组和提醒，且只展示生日月日。备注与原称呼分别保存，修改备注后仍可以原称呼识别重复测算。十个有效档案为上限。
- 每档案最多五个地址。收件人、详细地址和电话用独立地址密钥类别加密，只有档案所属账户可以读取、修改及设为默认。删除亲友档案后可在三十天内恢复，届满由 Worker 清除出生资料、解读和地址。本人档案保留在账户中。
- 通知偏好保存邮件和短信选择，事务性通知始终启用。配色、外观和列表视图可在账户中保存。到货和亲友等通知的实际发送随 D31 接入。持有与赠购区保留空状态，数据随 E 阶段接入。
- 开发店创建句柄为 `my-home` 的 My account 页面。可分配 `my-home` 模板时使用该模板，草稿预览也支持默认页面模板。Header 优先使用 **Orfate account home** 设置，其次自动使用 `my-home` 页面。开发店账号联调服务需开放签名请求的 `/me`、`/profiles` 和 `/preferences` 读取后再接入顾客入口。

## D7 作品查验

- 迁移 `0016`。访客可在 `/pages/verify` 查验刻印编号和卡片随机码。页面自动纠正易混字符、按四位分组并检查校验位。二维码可用 `/pages/verify#code=…` 带入卡片码，也兼容 `?code=…`。页面读入后清除地址栏中的码。
- 签名代理接口 `POST /v1/verify` 按编号核对当前有效卡片。编号不存在、码不匹配或作品已锁定都返回 `verify_failed`。每 IP 一分钟 10 次，一件作品一小时失败 5 次后锁定 1 小时。Redis 仅记录散列限频键和聚合计数。五分钟异常失败率由 `ORFATE_VERIFY_ALERT_MIN_ATTEMPTS` 和 `ORFATE_VERIFY_ALERT_FAILURE_PERCENT` 配置，初始值为 50 次和 80%。
- 成功响应显示作品名、商品主图、该卡片对应发货批次的单件照片和持有状态。私有照片通过 15 分钟有效的加密链接获取，卡片作废后旧链接即失效。作品认领、发货绑卡及退换时换卡由 E 阶段接入。
- 本地在临时测试库执行 `alembic upgrade head`，沿用 D2 的签名代理和本机 Redis。与 API 进程使用同一个本地数据目录和随机码查验密钥，运行以下命令生成一件带私有试验照片的样品。脚本会输出这张样例卡片的编号和随机码。

```powershell
$env:ORFATE_STOREFRONT_VERIFY_ENABLED = 'true'
$env:ORFATE_LOCAL_PIECE_LOOKUP_KEY = (python -c 'import base64,secrets; print(base64.b64encode(secrets.token_bytes(32)).decode())')
$env:ORFATE_PREVIEW_CATALOG_DATABASE_URL = 'postgresql://postgres@127.0.0.1:5432/orfate_preview'
$env:ORFATE_INTAKE_STAGING_DIR = (Join-Path (Get-Location) 'intake/workspace/verify-media')
python -m tools.seed_verify_preview
python -m uvicorn app.storefront:app --host 127.0.0.1 --port 8182
```

- 在另一个终端沿用 D2 的主题预览启动方式，打开 `http://127.0.0.1:4178/pages/verify`。同一个测试库重启时复用原查验密钥。开发店联调需核实短时照片转发及受信代理后的真实客户端 IP。Shopify App Proxy 通过 `X-Forwarded-For` 转发客户端地址。[Shopify App Proxy 认证](https://shopify.dev/docs/apps/build/online-store/app-proxies/authenticate-app-proxies)

## E1 购物袋与收藏

- 迁移 `0017`。通过 `/v1/cart` 管理商品、数量和选购对象。同一规格按对象分行，可把一行中的部分数量改给另一人。加袋、改数量和登录合并均不会预留或扣减库存，库存校验与预留由 E2 接入。
- 访客令牌由服务器签发，30 天有效，浏览器仅保存令牌。登录后在同一事务合并到该账户的购物袋并停用旧令牌。本人、亲友与未标注的分行分别保留。Shopify App Proxy 不转发用于此用途的 Cookie，预览和主题通过 `X-Orfate-Cart-Token` 传递令牌。[Shopify App Proxy 认证](https://shopify.dev/docs/apps/build/online-store/app-proxies/authenticate-app-proxies)
- `/v1/wishlist` 按商品和选购对象保存账户收藏。商品页继承本次浏览的对象，全部作品模式及手动选择 **No recipient** 时不标注。购物袋抽屉、独立页与收藏页都从服务器读取数据。
- 在本地测试库运行 `alembic upgrade head`。沿用 D2–D5 的 API、Redis、签名预览和样品数据。在 API 终端设置 `ORFATE_STOREFRONT_BAG_ENABLED=true`，在主题预览终端设置 `ORFATE_PREVIEW_BAG_ENABLED=true`。本地入口为 `/products/stone-study`、`/cart` 和 `/pages/wishlist`。
- 验证登录合并时，先在主题预览终端设置 `ORFATE_PREVIEW_GUEST=true` 并添加样品。保留浏览器和端口，将该值改为 `false` 后重启同一个预览，再刷新购物袋。预览使用固定的模拟客户。开发店需确认代理转发令牌头，并在主题设置中启用 Orfate 购物袋及为收藏页分配 `wishlist` 模板。

## E2 单地址结账

- 在本地测试库运行 `alembic upgrade head`，迁移到 `0018`。沿用 E1 的 API、Redis、签名代理、样品数据和购物袋设置。在 API 终端设置 `ORFATE_LOCAL_CHECKOUT_ENABLED=true`，在主题预览终端设置 `ORFATE_PREVIEW_CHECKOUT_ENABLED=true`。从 `/products/stone-study` 加袋，经 `/cart` 进入 `/pages/checkout`。
- 结账依次填写邮箱、选择或录入一个收货地址、核对金额与收件人。报价有效 15 分钟，获取报价不会生成订单或预留库存。确认提交时重新校验价格和库存，同一报价只能生成一个子订单和一个订单组编号。亲友商品标记为包裹不附价格单。多地址、加购服务、赠礼预告和电子贺卡保持关闭。
- 本地草稿生成待付款记录和库存预留，付款窗口为 12 小时。模拟付款页只展示订单摘要。运费默认 800 美分，税率默认 0%，分别由 `ORFATE_LOCAL_CHECKOUT_SHIPPING_MINOR` 和 `ORFATE_LOCAL_CHECKOUT_TAX_BPS` 配置，用于本地验收。
- Shopify 草稿订单支持设置预留截止时间并返回付款链接。开发店需核对实际库存预留、付款链接、配送与税费。[草稿订单输入](https://shopify.dev/docs/api/admin-graphql/latest/input-objects/DraftOrderInput) · [草稿订单付款链接](https://shopify.dev/docs/api/admin-graphql/latest/objects/DraftOrder)
- 迁移 `0026` 后，可在本地测试异步结账。提交时一起建立订单、库存预留和草稿任务，页面刷新后可继续查询付款状态。未付款取消与到期由 Worker 关闭远端草稿。异步开关默认关闭，已用模拟 Shopify 响应验收。[Worker 接入说明](infra/aws/README.md#shopify-草稿订单接入)
- 复现访客手机端结账时，在临时本地库载入 D5 合成目录，启动 D2–D5 与 E1–E2 的 API 功能，保留 Shopify 异步结账关闭。在测试终端设置 `ORFATE_PREVIEW_API_PORT`、`ORFATE_PREVIEW_SIGNING_SECRET` 和 `ORFATE_PREVIEW_GUEST=true`，构建主题后执行 `npm.cmd --prefix frontend/storefront run test:browser -- preview-checkout.spec.ts`。测试会创建合成订单并核对付款状态，Playwright 自动启动本地预览。
- 复现异步结账断网恢复时，在本地 API 和测试终端都设 `ORFATE_SHOPIFY_DRAFT_CHECKOUT_ENABLED=true`，保留预览用的本店域名并停用草稿 Worker。重启 API 后执行同一浏览器测试文件。测试模拟回执丢失和刷新后查询中断，再验证重试可查回原单。
- 要继续验收草稿 Worker 和付款补拉，使用全新的本地临时库 `orfate_mobile_test`，运行迁移、初始化 D5 合成目录，使用默认运费和税率。API 加设 `ORFATE_LOCAL_ORDERS_ENABLED=true`。测试终端使用与 API 相同的 `ORFATE_LOCAL_READING_KEY` 和 Redis 配置。将 `ORFATE_WORKER_DATABASE_URL` 指向该库的 `role_worker` 本机连接串，并将 `ORFATE_PREVIEW_DRAFT_WORKER_PYTHON` 设为安装了项目依赖的 Python 路径。运行 `npm.cmd --prefix frontend/storefront run test:browser -- preview-checkout.spec.ts --grep 'recovers the saved draft'`。测试用模拟 Shopify 响应恢复草稿，随后在没有付款回调的情况下执行补拉，并在访客查单页核对已付款状态。

## E3 订单

- 在本地测试库运行 `alembic upgrade head`，迁移到 `0019`。沿用 E2 的 API、Redis、密钥和签名预览。API 与 Celery Worker 都设置 `ORFATE_LOCAL_ORDERS_ENABLED=true`，预览终端设置 `ORFATE_PREVIEW_ORDERS_ENABLED=true`。启动 Worker 和 Beat，参照 D4 的命令。登录后在 `/pages/orders` 查看订单，访客在 `/pages/order-lookup` 用订单号和下单邮箱查单，每 IP 一小时五次。
- 在 API 和模拟终端使用 `orfate-preview.myshopify.com` 以及同一个本地 `ORFATE_SHOPIFY_WEBHOOK_SECRET`。下单后运行 `python -m tools.simulate_order_payment <订单号>`，端口默认 8182。模拟器向本机 API 投递签名事件，Worker 处理后刷新订单。重复付款事件不会额外扣库存。自己购买的已付款订单可保存签收后加入持有的意愿，绑定实物和签收联动随 E4–E5 接入。[Shopify Webhook 验签与去重](https://shopify.dev/docs/apps/build/webhooks)
- 普通订单的支付时限为 12 小时，Beat 每五分钟检查一次。到期或顾客取消未付订单时，本地适配器清除草稿与付款链接，预留随状态解除。已付款未发货的普通订单默认每账户每 UTC 自然月免费取消三次，超出后须确认费用。用 `ORFATE_LOCAL_CANCEL_FREE_PER_MONTH` 和 `ORFATE_LOCAL_CANCEL_FEE_MINOR` 设置本地样例，默认手续费 500 美分。退款金额和库存回加记入订单及库存流水。D7 正式手续费待定。
- 本地可为模拟账号 `10001` 设置 `ORFATE_LOCAL_VERIFIED_ORDER_CUSTOMER_ID=10001` 及 `ORFATE_LOCAL_VERIFIED_ORDER_EMAIL`，只接受以 `.test` 结尾的样例邮箱。用该邮箱以访客下单，再登录查看订单，可验收归单。开发店归单要先联调 Shopify 验证码身份。运行 `python -m tools.audit_order_retention` 只读核对相关订单，输出 `[]` 表示未发现缺项。首期不计积分。

- 订单付款回补随每小时对账运行。补拉核对真实草稿关联、美元总额、实收和退款状态。开关默认关闭，已用模拟 Shopify 数据验证。[订单对账说明](infra/aws/README.md#漏收付款回调的订单对账)

## E4 发货与绑卡

- 在本地测试库运行 `alembic upgrade head`，迁移到 `0020`。沿用 E3 的本地付款、C4 的录入工具和 D7 的查验设置。管理 API 与 Worker 设置 `ORFATE_LOCAL_SHIPPING_ENABLED=true`。管理 API 与店铺 API 共用 E2 的本地数据密钥、D7 的查验密钥和 C4 的私有照片目录。管理端构建后进入「订单」。订单写权限用于打包与发货，地址和联系方式另需 `field.contact`。
- 在已付款订单打开「拣货单」可打印子订单二维码。用相机、扫码枪或键盘输入子订单号与作品编号。服务器核对实际规格，并阻止两个订单同时占用同一件作品。礼品拣货单会标明不附价格单。手机相机使用 HTTPS 管理地址。
- 先按 C4 用本地录入工具推送每件作品的实拍图。用「随机码卡打印」生成带校验位的卡片并打印，二维码地址由 `ORFATE_LOCAL_CARD_VERIFY_URL` 指定。绑卡保存带密钥哈希与密文。发货时确认承运商和运单号，作品从 `card_bound` 转为 `sold`，买家订单只展示本次发货对应的实拍图。撤下已绑卡的作品或取消未发货订单时，该卡作废。
- 本地发货适配器按 Shopify `fulfillmentCreate` 的输入结构生成模拟回执。开发店联调需核对实际发货订单、明细映射、运单和通知。D24 录像设备待选，本地可记录录像位置的引用，默认保留 120 天，由 `ORFATE_LOCAL_PACKING_EVIDENCE_DAYS` 配置。[Shopify 发货接口](https://shopify.dev/docs/api/admin-graphql/latest/mutations/fulfillmentCreate)
- 迁移 `0029` 后，Shopify 订单可在管理端确认发货并等待 Worker 核对回执。已用模拟响应验证仓位、明细、运单和超时查回。库存对账会比较本地可售库存与配置仓位的 Shopify 可售库存，并记录差异供核对。两个开关默认关闭。[发货与库存对账说明](infra/aws/README.md#shopify-发货与库存对账)

## E5 签收与持有

- 在本地测试库运行 `alembic upgrade head`，迁移到 `0021`。沿用 E3 的签名事件与 Worker、E4 的打包和 D7 的查验设置。店铺 API、管理 API 和 Worker 均设置 `ORFATE_LOCAL_HOLDINGS_ENABLED=true`，预览终端设置 `ORFATE_PREVIEW_HOLDINGS_ENABLED=true`。
- 在管理端「订单」复制本地发货编号，运行 `python -m tools.simulate_delivery <本地发货编号>`。`--status in_transit` 可先模拟运输中。Worker 消费签名事件后更新订单，Beat 每小时检查无送达回传的包裹，本地默认发货后 14 天视作签收，由 `ORFATE_LOCAL_DELIVERY_FALLBACK_DAYS` 配置。真实承运商回传与正式兜底天数需在开发店确认。[Shopify 发货 Webhook](https://shopify.dev/docs/api/webhooks/latest#list-of-topics-fulfillments/update)
- 签收时自动处理买家已同意加入的自购作品。自购随机码在签收后按条件单独读取，作品已转归其他人时从原订单隐藏。客人可在 `/pages/verify` 查验两码，登录后确认认领。重复认领只提醒当前物主并告警团队，持有列表或提醒内可解除持有。有效持有由 PostgreSQL 的部分唯一索引约束。
- `/pages/my-pieces` 显示持有作品和本次发货实拍。亲友购买记录只显示已送达的作品，隐藏记录不影响订单和收礼人的持有。可保存私有的送礼人备注，或关联已有的共享档案。首发礼物通知及邀请仍按 E2 设置保持关闭。
- 管理端「作品编号与持有」核实子订单号后可补发卡片、作废退换件的卡片或记录维修。补发时只显示这次生成的新码，退换时解除持有，维修保留原卡和持有。可再售件重新发货时需上传新的实拍图并绑定新卡。

## E6 售后与退款

- 在本地测试库运行 `alembic upgrade head`，包含 `0022` 售后迁移。沿用 E2–E5 配置。店铺 API、管理 API 和 Worker 设置 `ORFATE_LOCAL_AFTERSALES_ENABLED=true`，本地店铺预览设置 `ORFATE_PREVIEW_AFTERSALES_ENABLED=true`。两端构建后，使用一笔已签收的测试订单验收。
- 店铺登录后，从「Orders」打开测试订单，在作品下选择「Request service」。运输中的作品可以报告运输问题，并上传至少一张照片。签收后的现货支持退货、换货、维修和运输问题。定制售后有独立的申请类型，随定制订单、发货和政策接入验收。「Returns and support」展示申请、处理通知、退回或寄出的单号与退款金额。
- 管理端「售后」可审核、登记退货运单、确认收到、录入检验和处置。完好或修复后可再售的作品回到可售库存。拆解时填写所回收物料的批次和数量，数量计入生产库存。报损记入库存流水。退换件撤销作品卡和持有。维修寄回原作品并保留作品卡及持有。选择换货时生成零元同 SKU 订单，由「订单」发货后回到原售后单确认结案。
- 本地样例用签收后 30 天、90 天内超过 3 次触发人工核查、大于 200 美元由另一名有权限的人员确认退款。天数、次数和退款阈值可通过 `.env.example` 的 `ORFATE_LOCAL_AFTERSALE_*` 项配置。退款以作品实付加按行分摊的税额计算，运费由正式政策确定。退款经本地 Shopify 模拟适配器，退货运单可生成本地测试编号。[Shopify 退款接口](https://shopify.dev/docs/api/admin-graphql/latest/mutations/refundCreate)
- 迁移 `0028` 后，已付款取消与售后退款审批可进入 Shopify 退款队列。已付款取消暂停发货，退款和 Shopify 取消都确认后回补本地库存。退货在退款确认后执行已选处置，包括库存、旧卡与持有记录。开关默认关闭，已用模拟 Shopify 响应验证。[退款 Worker 接入说明](infra/aws/README.md#shopify-退款与对账)
- 照片与 MP4 附件加密存在私有测试库，按登录身份和售后权限读取。访问链接有效期为 15 分钟，附件默认保留 90 天，由 Worker 定时清理。申请和处理通知随状态变更写入同一事务，顾客可在售后页查看进度。

## E7 元素变化邮件

- 在独立本地测试库运行 `alembic upgrade head`，包含 `0023` 邮件偏好与提醒迁移。店铺 API 和 Worker 设 `ORFATE_LOCAL_ELEMENT_EMAIL_ENABLED=true`。店铺预览设 `ORFATE_PREVIEW_ELEMENT_EMAIL_ENABLED=true`，构建主题，并把实际环回地址填入 `ORFATE_LOCAL_ELEMENT_EMAIL_ORIGIN`。内部演示使用 `ORFATE_LOCAL_READING_KEY` 与前序共用，店铺与 Worker 需用同一个本地密钥。
- 在已完成建档的测试账号保存一份有当期需求的本人解读，并在「Notifications」勾选「Element changes → Email」。开启亲友卡片的元素变化提醒后，邮件由账户主人收取。同一批次的本人和亲友提醒合为一封。Worker 每天筛选 7 天内到期的解读，用到期后一天预算，预测不改动当前解读。邮件只列日期及调高、调低的元素名称。实际无变化时跳过。
- 本地以滚动 7 天、30 天分别计数，默认最多 1 封和 4 封营销邮件。触及上限的提醒在仍有效时顺延，到期则记为拦下。Worker 每 5 分钟扫描过期解读，以到期后 5 分钟重算并保留历史。过期的已保存档案在读取时也会重算当前结果。
- 测试接入仅使用 `.test` 地址。设置 `ORFATE_ELEMENT_EMAIL_TEST_DATABASE_URL` 为具有测试造数权限的环回数据库连接，然后执行下面三条命令。把 `10001` 改为预览使用的测试客户 ID。模拟命令将该测试客户的提醒推进到预告窗口。邮件及档案同步结果写入加密的本地记录。真实邮箱投递、订阅写入和流配置等到 Klaviyo 开发联调。[Klaviyo 档案接口](https://developers.klaviyo.com/en/reference/create_or_update_profile) · [Klaviyo 事件接口](https://developers.klaviyo.com/en/reference/events_api_overview)

  ```powershell
  python -m tools.local_element_email --customer 10001 contact --email developer@example.test
  python -m tools.local_element_email --customer 10001 simulate
  python -m tools.local_element_email --customer 10001 show
  ```

- 打开 `show` 输出的管理链接，在 30 天内可免登录修改邮箱主题或关闭营销邮件。令牌通过页面片段与请求正文传递，邮件退订保留短信设置。测试退订 webhook 时设置 `ORFATE_KLAVIYO_WEBHOOK_SECRET` 和 `ORFATE_KLAVIYO_WEBHOOK_ACCOUNT`，通过 `/webhooks/klaviyo` 校验签名、去重并记录撤回。开发联调前需确认账户具备系统 webhook 资格。[Klaviyo 系统 webhook](https://developers.klaviyo.com/en/docs/working_with_system_webhooks)

## F1 上线前只读检查

运行 `python -m tools.preflight` 核对配置、主题变量、商品与作品号段、权限及入口、凭证、备份、恢复和订单留存。迁移 `0024` 为 `role_readonly` 提供专用查询。测试与生产环境按本环境和候选提交附上证据，待核验和差异会返回非零退出码。见 [只读检查与证据准备](tools/preflight/README.md)。

## F2 待核实事项清单

见 [外部事实与上线核实记录](acceptance/F2-verification.md)。项目负责人已确认 V11a 的 Shopify 应用创建入口校订，卷 4 §6.1 本地单卷 HTML 已更新，开发店实际安装和授权仍待联调。

## F3 本地验收台账

见 [验收记录与截图索引](acceptance/F3-acceptance.md)。本地截图覆盖 28 个主题模板及测算结果样例，记录设计变量、无障碍复测与各卷仍待实测的项目。

## F4 回退准备

见 [回退手册与本地演练](acceptance/F4-rollback.md)。本地已演练关闭功能、切回主题和服务器镜像、回退可逆迁移。AWS 与 Shopify 开发店的真实切回待测试环境验收。

## F5 上线日准备

见 [上线关口、执行顺序与 72 小时值守](acceptance/F5-launch.md)。日报工具和只读聚合已在本地验证，正式发布和运行数据待环境就绪。

## 待处理事项

| 项目 | 当前结果 | 后续处理 |
|---|---|---|
| D2 客户身份 | 建档、完善资料及称呼和自定义 ID 的修改已接入本地流程。开发店 `orfate-dev-bpug5ck1.myshopify.com` 已通过临时隧道验证顾客身份三态 | 将 App Proxy 切至 AWS 测试服务后复测三态，再开启店铺账号接口。见 [V10 核验步骤](infra/aws/README.md#d2-开发店身份核验v10) |
| D3 外部接入 | 测算与解读已接入本地流程 | D30 地点与时区、D31 邮件、正式加密密钥和开发店验收 |
| D4 AI 供应商与正文 | 生成链路及文案管理可用本地样例验收 | 确认真实模型、供应商的数据留存条款、隐私文案和开发店代理转发 |
| D5 店铺联调 | 列表、详情和搜索已接入本地预览 | 开发店 App Proxy、真实商品资料、原生加袋、客服链接和促销配置联调。到货邮件在 D31 接入，购物袋档案绑定在 E 阶段接入 |
| D6 账户生命周期 | 主页、本人及亲友档案、地址和偏好已接入本地流程 | 邮箱、手机与找回等待 D11 和 D31 接入。整账户销户等待订单匿名化、审计脱敏及 Shopify 合规删数联调。持有与为亲友购买的数据随 E 阶段接入 |
| D7 查验联调 | 本地支持访客查验、限频锁定、两码认领和换卡 | 开发店 App Proxy、真实客户端 IP 和托管查验密钥联合验收 |
| E1 购物袋联调 | 加袋、数量、选购标注、访客合并和收藏已接入本地 | 开发店真实登录与代理令牌头联调 |
| E2 结账联调 | 本地已验证单地址结账、异步草稿、刷新后查询付款链接和未付关闭 | 在开发店验证库存预留、运费、税费、付款链接有效期和付款与删除并发 |
| E3 订单联调 | 已接入本地签名支付、订单查询、超时、取消退款、留存审计与漏收付款回补 | 接通真实草稿和读取权限，在开发店验证付款、漏收回补、草稿删除及退款，接通验证码归单并确认 D7 正式手续费 |
| E4 发货联调 | 本地已覆盖拣货、绑卡、实拍图、Shopify 发货队列和回执恢复 | 实机验收相机、扫码枪和打印。开发店验收 Shopify 仓位、发货与运单，D24 选型后接入录像系统 |
| E5 签收与持有联调 | 本地支持签收、自动加入持有、认领与卡片处理 | 验证真实承运商回传并确定兜底天数，验收实体补发卡 |
| E6 售后与退款联调 | 本地支持售后申请、审核处置、换货与模拟退款。已付款取消和售后原交易退款流程已通过模拟测试 | 到开发店验证原路退款、Shopify 订单关闭、远端库存、运单与 App Proxy。确认 D25 退换货政策和补差价，随定制流程验收定制售后，并接入 D31 事务邮件 |
| E7 邮件联调 | 本地完成元素变化提醒、当期重算、模拟 Klaviyo 事件和退订回写 | 接入已核验的账号邮箱、真实 Klaviyo 档案与订阅同步、发送流和系统 webhook |
| 管理工具的后续接入 | 现有库接入了编号检索、联系方式和随机码查验接口、待审批、告警与备份 | 待办、工单提及、任务结果与审批结果通知随业务模块接入。作品和客户数据写入上线时共同验证查找格式 |

## GitHub 与 AWS

云平台为 AWS，部署国家为美国。GitHub 私有远端建立后，启用主分支审阅，将 CI 设为必需检查，并指定具有仓库写权限的 `vendor/` CODEOWNERS 审批人。

CI 覆盖代码检查、集成测试、参考代码校验、凭证扫描、CloudFormation 校验和两种镜像构建。AWS 发布流程按卷 6 §2.1 串联测试部署、人工批准、生产前快照、生产部署与冒烟。云账户、网络、密钥、备份和恢复的执行步骤见 [AWS 运维说明](infra/aws/README.md)。

<!-- WO19 temporary CI validation: failure injection removed. -->
