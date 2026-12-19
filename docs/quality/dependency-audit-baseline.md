# 依赖漏洞扫描基线（WO27）

- 扫描日期：2026-12-18（UTC+8）
- 基线提交：`c9aebde`（WO26 合并后的 `origin/main`）
- 工单：[WO27](../work-orders/WO27-dependency-audit-baseline.md)
- 性质：**只记录基线，不拦截合并**；本单不升级、不锁定、不替换任何依赖
- CI 任务：`dependency-audit`（报告型，未加入 `gate` 的 `needs`），产物名 `dependency-audit`

## 扫描对象与工具

| 清单 | 工具 | 版本 | 范围 |
| --- | --- | --- | --- |
| `requirements.txt` | `pip-audit` | 2.10.1 | 全部直接依赖（Python 3.12） |
| `frontend/admin/package-lock.json` | `npm audit` | npm 11.21.3（Node v26.14.0） | `--omit=dev` 运行时依赖；完整依赖树 |
| `frontend/storefront/package-lock.json` | `npm audit` | npm 11.21.3（Node v26.14.0） | `--omit=dev` 运行时依赖；完整依赖树 |

本地扫描用 Node v26.14.0（仓库 `.nvmrc` 与 CI 为 24），`npm audit` 的判定来自同一 npm registry 公告库；数量已与 PR 上 `dependency-audit` 产物核对。

## 总览（漏洞包数量，按严重级别）

| 清单 | 范围 | critical | high | moderate | low | info | 合计 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Python `requirements.txt` | 全部 | 0 | 0 | 0 | 0 | 0 | 0 |
| `frontend/admin` | 运行时（`--omit=dev`） | 0 | 0 | 0 | 0 | 0 | 0 |
| `frontend/admin` | 完整依赖树 | 1 | 0 | 0 | 0 | 0 | 1 |
| `frontend/storefront` | 运行时（`--omit=dev`） | 0 | 0 | 0 | 0 | 0 | 0 |
| `frontend/storefront` | 完整依赖树 | 1 | 0 | 4 | 0 | 0 | 5 |

Python 侧 `pip-audit` 输出 `No known vulnerabilities found`；两个前端在 `--omit=dev` 下均无漏洞，说明**生产运行时依赖当前无已知漏洞**。完整依赖树的告警全部落在构建/检查工具（devDependencies）及其传递依赖上。

## 明细

下表是 2026-12-18 的升级前快照，数字保留不删；`vite` 两条告警已由 WO28 修复，见文末[更新记录（WO28）](#更新记录wo28)。

### Python `requirements.txt`

无已知漏洞，无明细行。

### `frontend/admin`（完整依赖树）

| 包 | 当前版本 | 修复版本 | 依赖类型 | 严重级别 | 公告 |
| --- | --- | --- | --- | --- | --- |
| `vite` | 7.3.6 | 7.3.8 | 开发依赖 | critical（同一版本区间汇总 6 条公告：1 critical、1 high、3 moderate、1 low） | [GHSA-p4f5-76q4-ffq7](https://github.com/advisories/GHSA-p4f5-76q4-ffq7)（critical）、[GHSA-r825-w8mm-5pxw](https://github.com/advisories/GHSA-r825-w8mm-5pxw)、[GHSA-698v-4r3x-3vcv](https://github.com/advisories/GHSA-698v-4r3x-3vcv)、[GHSA-587h-7wmj-h5pm](https://github.com/advisories/GHSA-587h-7wmj-h5pm)（high）、[GHSA-9jrq-w75r-8gcw](https://github.com/advisories/GHSA-9jrq-w75r-8gcw)、[GHSA-rq7h-c2jc-7f22](https://github.com/advisories/GHSA-rq7h-c2jc-7f22) |

### `frontend/storefront`（完整依赖树）

| 包 | 当前版本 | 修复版本 | 依赖类型 | 严重级别 | 公告 |
| --- | --- | --- | --- | --- | --- |
| `vite` | 7.3.6 | 7.3.8 | 开发依赖 | critical（同 admin，6 条公告汇总） | 见上表 `vite` 行 |
| `glob` | 8.1.0 | 无可用修复 | 开发依赖（经 `@shopify/theme-check-node` 传递） | moderate | [GHSA-c6wh-w8c3-cv3g](https://github.com/advisories/GHSA-c6wh-w8c3-cv3g) |
| `minimatch` | 10.2.6 | 无可用修复 | 开发依赖（经 `@shopify/theme-check-common` 传递） | moderate | [GHSA-g3hv-75wg-m249](https://github.com/advisories/GHSA-g3hv-75wg-m249)、[GHSA-c859-jr93-m5j4](https://github.com/advisories/GHSA-c859-jr93-m5j4) |
| `@shopify/theme-check-node` | 4.0.2 | 无可用修复 | 开发依赖 | moderate（因依赖 `glob`） | 同 `glob` 行 |
| `@shopify/theme-check-common` | 4.0.2 | 无可用修复 | 开发依赖（传递） | moderate（因依赖 `minimatch`） | 同 `minimatch` 行 |

`glob`、`minimatch` 及两个 `@shopify/theme-check-*` 条目是同一依赖链上的重复计数：实际独立公告为 `glob` 1 条、`minimatch` 2 条，npm 将受影响的上游包也计入 `vulnerabilities`，因此 storefront 合计显示 5 个条目。

## 建议（本单不执行）

| 项 | 建议 | 理由 |
| --- | --- | --- |
| `vite` 7.3.6 → 7.3.8（admin、storefront） | 升级 | 修复版本已发布；两处精确锁定 7.3.6，需改 `package.json` 与锁文件（WO28 已执行）。涉及构建与本地开发服务器，升级后跑 build/check/test。当前 `vite` 仅用于构建与本地预览，不进入生产运行时。 |
| `glob` / `minimatch`（storefront） | 暂缓 | 上游暂无修复版本；仅用于 `@shopify/theme-check-node` 的主题静态检查（开发/CI 工具），不随主题包上线。跟踪上游发布后再评估。 |
| `@shopify/theme-check-node` / `@shopify/theme-check-common` | 暂缓 | 随 `glob`、`minimatch` 的上游修复一起解决，无独立升级路径。 |
| Python 依赖 | 不受影响 | 当前锁定版本无已知漏洞；后续新增或升级依赖时重跑本基线。 |

## 更新记录（WO28）

- 升级日期：2026-12-19（UTC+8）
- 工单：[WO28 vite 升级到 7.3.8](../work-orders/WO28-vite-upgrade.md)；分支 `trae/wo28-vite-upgrade`，基线 `d72d60e`
- 升级提交：`8f9d906`（`chore(deps): 升级 vite 到 7.3.8（admin、storefront）`）
- 变更内容：`frontend/admin`、`frontend/storefront` 的 `vite` 由精确锁定 `7.3.6` 改为精确锁定 `7.3.8`；两个锁文件只变 `vite` 的 `version`、`resolved`、`integrity`，无其他包变动
- 工具：npm 11.21.3（Node v24.24.0，与 `.nvmrc`、CI 一致）

升级后各清单数量（`npm audit`，2026-12-19）：

| 清单 | 范围 | critical | high | moderate | low | info | 合计 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Python `requirements.txt` | 全部 | 0 | 0 | 0 | 0 | 0 | 0 |
| `frontend/admin` | 运行时（`--omit=dev`） | 0 | 0 | 0 | 0 | 0 | 0 |
| `frontend/admin` | 完整依赖树 | 0 | 0 | 0 | 0 | 0 | 0 |
| `frontend/storefront` | 运行时（`--omit=dev`） | 0 | 0 | 0 | 0 | 0 | 0 |
| `frontend/storefront` | 完整依赖树 | 0 | 0 | 4 | 0 | 0 | 4 |

admin 的 `vite` 告警清零（升级前完整树 1 条条目，汇总 6 条公告）；storefront 只剩 `glob`、`minimatch`、`@shopify/theme-check-node`、`@shopify/theme-check-common` 共 4 条 moderate，属上游无修复的预期项，按 WO28 不在范围继续暂缓。上文 2026-12-18 的基线数字作为升级前快照保留。

## 复现命令

```bash
# Python 3.12 独立虚拟环境
python3.12 -m venv .venv
.venv/bin/python -m pip install pip-audit==2.10.1
.venv/bin/pip-audit --requirement requirements.txt --format json --output python-audit.json
.venv/bin/pip-audit --requirement requirements.txt

# 前端（分别在 frontend/admin 与 frontend/storefront 执行）
npm ci
npm audit --omit=dev --json
npm audit --omit=dev
npm audit --json
npm audit
```

CI 的 `dependency-audit` 任务执行同样的命令，并把 JSON 与文本输出上传为 `dependency-audit` 产物，供审核比对。

## 局限

- `pip-audit` 与 `npm audit` 依赖公开漏洞库（PyPI/OSV 与 npm registry），扫描结果随时间变化；本文件是 2026-12-18 的快照。
- npm 的严重级别取同一包多条公告中的最高级别；`vite` 行的 critical 来自 `GHSA-p4f5-76q4-ffq7`，其余 5 条公告级别更低。
- 本单只做报告，任何升级或替换按独立工单处理；是否将本任务改为必过检查，待基线清零后由项目负责人决定。
