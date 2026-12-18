# WO11｜直接写入点盘点（步骤 6）

基于本候选 app/ 源代码逐文件扫描 SQL 字符串 INSERT/UPDATE/DELETE/TRUNCATE 和 SQLAlchemy insert/update/delete 调用，排除 SELECT FOR UPDATE，保留动态 SQL 的函数位置。下表给出源文件及行号、函数、写入类型、处理归属。管理工具直接操作如已有业务事务或 packing.audit，新增事件在同一事务追加；其内部辅助表写入以该业务事件和关联对象/单据作为证据，逐字段重构在后续字段注册工单核对。非员工触发的顾客、外部及后台自动任务保留待补。内部状态、幂等键、同步缓存与凭据维护只追溯上层行为，禁止将秘密字段复制到追溯事件。

| 文件:行 | 函数 | 写入 | 处理 |
| --- | --- | --- | --- |
| `app/admin/auth.py:132` | `setup_password` | INSERT INTO admin_credentials | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:145` | `_alert` | INSERT INTO alerts | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:151` | `_failed` | UPDATE admin_credentials | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:163` | `_failed` | UPDATE admin_credentials | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:226` | `_challenge` | DELETE FROM admin_challenges | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:235` | `_challenge` | INSERT INTO admin_challenges | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:317` | `_session` | UPDATE admin_sessions | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:388` | `_verify_totp` | UPDATE admin_credentials | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:425` | `_verify_passkey` | INSERT INTO admin_passkeys | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:457` | `_verify_passkey` | UPDATE admin_passkeys | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:498` | `_remember_device` | INSERT INTO admin_devices | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:569` | `verify` | DELETE FROM admin_challenges | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:574` | `verify` | DELETE FROM admin_challenges | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:577` | `verify` | UPDATE admin_credentials | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:588` | `verify` | UPDATE admin_sessions | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:611` | `verify` | INSERT INTO admin_sessions | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:637` | `consume_reauth` | UPDATE admin_sessions | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/auth.py:672` | `sign_out` | DELETE FROM admin_sessions | 身份安全流程补事件；凭据/计数/会话维护不记录字段原值 |
| `app/admin/catalog_routes.py:275` | `upload_product_media` | INSERT INTO media_files | 员工入口；服务层事件或同事务直接追加（敏感读双写） |
| `app/admin/catalog_routes.py:409` | `create_product` | UPDATE media_files | 员工入口；服务层事件或同事务直接追加（敏感读双写） |
| `app/admin/catalog_routes.py:501` | `update_product` | UPDATE media_files | 员工入口；服务层事件或同事务直接追加（敏感读双写） |
| `app/admin/customer_routes.py:238` | `view_full_birth` | INSERT INTO access_log | 员工入口；服务层事件或同事务直接追加（敏感读双写） |
| `app/admin/customer_routes.py:249` | `view_full_birth` | INSERT INTO alerts | 员工入口；服务层事件或同事务直接追加（敏感读双写） |
| `app/admin/customer_routes.py:300` | `delete_customer` | 受控函数 delete_customer_account | 员工删户入口同事务顾客对象事件，原匿名化留单逻辑保留 |
| `app/admin/customer_routes.py:308` | `delete_customer` | INSERT INTO alerts | 已补同事务顾客对象事件，匿名删除和留单逻辑不变 |
| `app/admin/procurement_routes.py:227` | `supplier_detail` | INSERT INTO access_log | 员工入口；服务层事件或同事务直接追加（敏感读双写） |
| `app/admin/procurement_routes.py:522` | `receive` | SQLAlchemy insert | 员工入口；服务层事件或同事务直接追加（敏感读双写） |
| `app/admin/routes.py:94` | `issue_intake_token` | DELETE FROM intake_tokens | 员工入口；服务层事件或同事务直接追加（敏感读双写） |
| `app/admin/routes.py:98` | `issue_intake_token` | INSERT INTO intake_tokens | 员工入口；服务层事件或同事务直接追加（敏感读双写） |
| `app/admin/shipping_routes.py:147` | `view` | INSERT INTO access_log | 员工入口；服务层事件或同事务直接追加（敏感读双写） |
| `app/admin/shopify_routes.py:180` | `confirm_batch` | UPDATE shopify_write_batches | 员工入口；服务层事件或同事务直接追加（敏感读双写） |
| `app/admin/shopify_routes.py:258` | `resolve_shopify_drift` | UPDATE shopify_drift | 员工入口；服务层事件或同事务直接追加（敏感读双写） |
| `app/admin/workspace.py:292` | `_sensitive_search` | INSERT INTO access_log | 员工入口；服务层事件或同事务直接追加（敏感读双写） |
| `app/admin_system/approvals.py:371` | `_execute_freeze` | DELETE FROM admin_sessions | 审批或系统执行事务事件；凭据撤销不写原值 |
| `app/admin_system/approvals.py:372` | `_execute_freeze` | DELETE FROM admin_challenges | 审批或系统执行事务事件；凭据撤销不写原值 |
| `app/admin_system/approvals.py:373` | `_execute_freeze` | DELETE FROM admin_devices | 审批或系统执行事务事件；凭据撤销不写原值 |
| `app/core/service.py:183` | `create` | SQLAlchemy insert | 服务层与发布 N 双写桥接；事件与业务同事务 |
| `app/core/service.py:197` | `_change` | SQLAlchemy update | 服务层与发布 N 双写桥接；事件与业务同事务 |
| `app/core/service.py:282` | `_write_history` | SQLAlchemy insert | 服务层与发布 N 双写桥接；事件与业务同事务 |
| `app/core/service.py:372` | `_finish_operation` | SQLAlchemy insert | 服务层与发布 N 双写桥接；事件与业务同事务 |
| `app/core/service.py:664` | `undo` | INSERT INTO operation_reversals | 服务层与发布 N 双写桥接；事件与业务同事务 |
| `app/core/service.py:678` | `undo` | SQLAlchemy update | 服务层与发布 N 双写桥接；事件与业务同事务 |
| `app/core/trace.py:102` | `append_event` | INSERT INTO trace_events | 追溯写入器（自身账本，不重复追溯） |
| `app/core/trace.py:139` | `append_event` | INSERT INTO trace_event_objects | 追溯写入器（自身账本，不重复追溯） |
| `app/core/trace.py:147` | `append_event` | INSERT INTO trace_event_objects | 追溯写入器（自身账本，不重复追溯） |
| `app/core/trace.py:160` | `append_event` | INSERT INTO trace_event_documents | 追溯写入器（自身账本，不重复追溯） |
| `app/intake/routes.py:165` | `create_batch` | INSERT INTO intake_batches | commit 服务层事件；上传与预览/录入过程待后续 |
| `app/intake/routes.py:188` | `set_entries` | UPDATE intake_batches | commit 服务层事件；上传与预览/录入过程待后续 |
| `app/intake/routes.py:234` | `set_file` | INSERT INTO intake_files | commit 服务层事件；上传与预览/录入过程待后续 |
| `app/intake/routes.py:245` | `set_file` | UPDATE intake_batches | commit 服务层事件；上传与预览/录入过程待后续 |
| `app/intake/routes.py:428` | `preview` | UPDATE intake_batches | commit 服务层事件；上传与预览/录入过程待后续 |
| `app/intake/routes.py:580` | `commit` | UPDATE intake_batches | commit 服务层事件；上传与预览/录入过程待后续 |
| `app/inventory/actions.py:45` | `command` | INSERT INTO inventory_actions | 员工服务层事务关联动作/库存；内部计数或流水已由业务事件覆盖 |
| `app/inventory/actions.py:63` | `command` | UPDATE inventory_actions | 员工服务层事务关联动作/库存；内部计数或流水已由业务事件覆盖 |
| `app/inventory/ledger.py:8` | `movement` | SQLAlchemy insert | 员工服务层事务关联动作/库存；内部计数或流水已由业务事件覆盖 |
| `app/orders/aftersale_inventory.py:11` | `movement` | INSERT INTO stock_movements | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/aftersale_inventory.py:47` | `recover` | INSERT INTO material_stock | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/aftersale_inventory.py:72` | `dispose` | UPDATE variants | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/aftersale_inventory.py:143` | `replacement` | INSERT INTO orders | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/aftersale_inventory.py:162` | `replacement` | UPDATE orders | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/aftersale_inventory.py:166` | `replacement` | INSERT INTO order_items | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/aftersale_inventory.py:173` | `replacement` | UPDATE orders | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/aftersale_inventory.py:180` | `replacement` | UPDATE variants | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/aftersale_media.py:119` | `save` | INSERT INTO aftersale_evidence | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/aftersale_workflow.py:101` | `refund` | UPDATE orders | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/aftersale_workflow.py:238` | `process` | UPDATE aftersales | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/aftersales.py:48` | `event` | INSERT INTO aftersale_events | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/aftersales.py:104` | `submit` | INSERT INTO aftersales | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/aftersales.py:122` | `submit` | UPDATE aftersales | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/delivery.py:19` | `update_order` | UPDATE orders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/delivery.py:32` | `apply_delivery` | UPDATE shipments | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/delivery.py:38` | `apply_delivery` | UPDATE shipments | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/holdings.py:30` | `add_holding` | INSERT INTO holdings | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/holdings.py:59` | `remove_holding` | UPDATE holdings | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/lifecycle.py:77` | `mark_paid` | UPDATE order_items | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/lifecycle.py:84` | `mark_paid` | UPDATE orders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/lifecycle.py:137` | `record_cancellation` | UPDATE orders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/lifecycle.py:162` | `cancel_pending` | UPDATE orders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/lifecycle.py:246` | `cancel_order` | UPDATE orders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/lifecycle.py:255` | `cancel_order` | INSERT INTO cancel_counters | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/lifecycle.py:278` | `finish_paid_cancellation` | UPDATE orders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/orders/packing.py:22` | `audit` | INSERT INTO operations | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:28` | `audit` | INSERT INTO change_history | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:81` | `begin` | INSERT INTO shipments | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:143` | `pick` | INSERT INTO shipment_picks | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:162` | `stock_cards` | INSERT INTO issued_piece_codes | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:231` | `bind` | INSERT INTO piece_cards | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:240` | `bind` | UPDATE pieces | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:257` | `remove_pick` | UPDATE piece_cards | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:266` | `remove_pick` | UPDATE pieces | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:271` | `remove_pick` | DELETE FROM shipment_picks | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:408` | `finish_dispatch` | UPDATE order_items | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:412` | `finish_dispatch` | UPDATE piece_photos | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:416` | `finish_dispatch` | UPDATE pieces | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:420` | `finish_dispatch` | UPDATE shipments | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:427` | `finish_dispatch` | UPDATE orders | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/packing.py:433` | `finish_dispatch` | DELETE FROM shipment_picks | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/refund_workflow.py:51` | `finish_aftersale` | UPDATE aftersales | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/orders/refund_workflow.py:74` | `review_aftersale` | UPDATE aftersales | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/outreach/consents.py:18` | `record` | INSERT INTO consents | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/consents.py:48` | `set_email_settings` | INSERT INTO preferences | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/klaviyo.py:122` | `sync` | UPDATE outreach_contacts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/klaviyo.py:137` | `send` | INSERT INTO outreach_log | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/klaviyo.py:238` | `apply_suppressions` | INSERT INTO klaviyo_unsubscribe_receipts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/klaviyo.py:250` | `apply_suppressions` | UPDATE outreach_contacts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/klaviyo.py:356` | `sync` | UPDATE outreach_contacts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/klaviyo.py:373` | `sync` | UPDATE outreach_contacts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/klaviyo.py:393` | `send` | INSERT INTO outreach_log | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/klaviyo_webhooks.py:98` | `apply_unsubscribes` | INSERT INTO klaviyo_unsubscribe_receipts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/klaviyo_webhooks.py:108` | `apply_unsubscribes` | UPDATE outreach_contacts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/reminders.py:45` | `scan` | INSERT INTO element_reminders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/reminders.py:121` | `mark` | UPDATE element_reminders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/reminders.py:127` | `log_wait` | INSERT INTO outreach_log | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/outreach/reminders.py:218` | `deliver` | UPDATE element_reminders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/pieces/numbering.py:55` | `allocate` | UPDATE piece_number_counters | 员工服务层事务关联动作/库存；内部计数或流水已由业务事件覆盖 |
| `app/pieces/numbering.py:65` | `allocate` | INSERT INTO piece_number_counters | 员工服务层事务关联动作/库存；内部计数或流水已由业务事件覆盖 |
| `app/pieces/numbering.py:79` | `allocate` | UPDATE piece_number_counters | 员工服务层事务关联动作/库存；内部计数或流水已由业务事件覆盖 |
| `app/pieces/service.py:10` | `retire_returned_piece` | UPDATE piece_cards | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/pieces/service.py:14` | `retire_returned_piece` | UPDATE holdings | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/pieces/service.py:21` | `retire_returned_piece` | UPDATE pieces | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/pieces/service.py:25` | `retire_returned_piece` | UPDATE piece_photos | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/pieces/service.py:69` | `customer_service` | UPDATE piece_cards | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/pieces/service.py:78` | `customer_service` | INSERT INTO piece_cards | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/pieces/service.py:85` | `customer_service` | UPDATE pieces | 业务步骤由 packing.audit 追加事件；自动履约后续细分待补 |
| `app/reading_ai/workflow.py:60` | `prepare` | INSERT INTO reading_texts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/reading_ai/workflow.py:92` | `expire` | UPDATE reading_texts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/reading_ai/workflow.py:199` | `claim_job` | UPDATE ai_call_logs | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/reading_ai/workflow.py:217` | `claim_job` | UPDATE reading_texts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/reading_ai/workflow.py:246` | `write_stream` | UPDATE reading_texts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/reading_ai/workflow.py:262` | `finish` | UPDATE reading_texts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/reading_ai/workflow.py:273` | `finish` | UPDATE reading_texts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/reading_ai/workflow.py:281` | `finish` | UPDATE ai_call_logs | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/reading_ai/workflow.py:311` | `run_one` | INSERT INTO ai_call_logs | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/draft_dispatch.py:76` | `enqueue` | INSERT INTO shopify_checkout_drafts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/draft_dispatch.py:103` | `claim` | UPDATE shopify_checkout_drafts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/draft_dispatch.py:117` | `_set_state` | UPDATE shopify_checkout_drafts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/draft_dispatch.py:150` | `_publish` | UPDATE orders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/draft_dispatch.py:388` | `_finish_close_failure` | UPDATE shopify_checkout_drafts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/fulfillment_dispatch.py:25` | `_state` | UPDATE shopify_fulfillment_dispatches | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/fulfillment_dispatch.py:106` | `_finish` | UPDATE order_items | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/fulfillment_dispatch.py:148` | `_prepare` | UPDATE shopify_fulfillment_dispatches | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/fulfillment_dispatch.py:172` | `_send` | UPDATE shopify_fulfillment_dispatches | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/fulfillment_intents.py:42` | `enqueue` | INSERT INTO shopify_fulfillment_dispatches | 员工触发的队列提交由业务事件/操作号关联；异步投递状态待后续 |
| `app/shopify/mirror.py:119` | `observe` | INSERT INTO shopify_managed_values | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/mirror.py:143` | `record_difference` | UPDATE shopify_drift | 补写未知来源差异新增、变化、恢复事件 |
| `app/shopify/mirror.py:164` | `record_difference` | INSERT INTO shopify_drift | 补写未知来源差异新增、变化、恢复事件 |
| `app/shopify/mirror.py:194` | `record_difference` | UPDATE shopify_drift | 补写未知来源差异新增、变化、恢复事件 |
| `app/shopify/mirror.py:233` | `product_record` | UPDATE products | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/mirror.py:248` | `product_record` | INSERT INTO products | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/mirror.py:371` | `mirror_variant` | INSERT INTO variants | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/mirror.py:594` | `handle_compliance` | INSERT INTO consents | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/mirror.py:602` | `handle_compliance` | UPDATE outreach_contacts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/order_reconciliation.py:76` | `review_payment` | INSERT INTO alerts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/outbox.py:33` | `alert` | INSERT INTO alerts | 员工触发的队列提交由业务事件/操作号关联；异步投递状态待后续 |
| `app/shopify/outbox.py:105` | `enqueue` | INSERT INTO shopify_write_batches | 员工触发的队列提交由业务事件/操作号关联；异步投递状态待后续 |
| `app/shopify/outbox.py:117` | `enqueue` | INSERT INTO shopify_outbox | 员工触发的队列提交由业务事件/操作号关联；异步投递状态待后续 |
| `app/shopify/outbox.py:156` | `set_expected` | INSERT INTO shopify_managed_values | 员工触发的队列提交由业务事件/操作号关联；异步投递状态待后续 |
| `app/shopify/outbox.py:197` | `record_inventory_quantity` | INSERT INTO shopify_mirror_inventory | 员工触发的队列提交由业务事件/操作号关联；异步投递状态待后续 |
| `app/shopify/outbox.py:261` | `flush_one` | UPDATE shopify_outbox | 员工触发的队列提交由业务事件/操作号关联；异步投递状态待后续 |
| `app/shopify/outbox.py:283` | `flush_one` | UPDATE shopify_outbox | 员工触发的队列提交由业务事件/操作号关联；异步投递状态待后续 |
| `app/shopify/outbox.py:318` | `flush_one` | UPDATE shopify_outbox | 员工触发的队列提交由业务事件/操作号关联；异步投递状态待后续 |
| `app/shopify/outbox.py:334` | `flush_one` | UPDATE shopify_outbox | 员工触发的队列提交由业务事件/操作号关联；异步投递状态待后续 |
| `app/shopify/outbox.py:356` | `flush_one` | UPDATE shopify_outbox | 员工触发的队列提交由业务事件/操作号关联；异步投递状态待后续 |
| `app/shopify/product_sync.py:1` | `模块` | UPDATE Shopify | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/product_sync.py:262` | `execute_product_upsert` | UPDATE products | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/product_sync.py:340` | `execute_product_upsert` | UPDATE variants | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/product_sync.py:397` | `execute_product_upsert` | UPDATE products | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/reconcile.py:35` | `reconcile` | INSERT INTO shopify_sync_runs | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/reconcile.py:47` | `reconcile` | UPDATE shopify_sync_runs | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/reconcile.py:61` | `reconcile` | UPDATE shopify_sync_runs | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/refund_dispatch.py:24` | `_state` | UPDATE shopify_refund_requests | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/refund_dispatch.py:100` | `_observe` | UPDATE orders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/refund_dispatch.py:184` | `_close_order` | UPDATE shopify_refund_requests | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/refund_dispatch.py:224` | `_run` | UPDATE shopify_refund_requests | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/refund_intents.py:107` | `enqueue_intent` | INSERT INTO shopify_refund_requests | 员工触发的队列提交由业务事件/操作号关联；异步投递状态待后续 |
| `app/shopify/webhooks.py:37` | `accept` | SQLAlchemy insert | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/webhooks.py:86` | `accept` | SQLAlchemy update | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/shopify/webhooks.py:133` | `process` | SQLAlchemy update | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/accounts.py:78` | `lock_customer` | INSERT INTO customers | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/accounts.py:132` | `update_profile` | UPDATE customers | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/accounts.py:146` | `update_profile` | INSERT INTO customer_name_changes | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/accounts.py:165` | `read_account` | UPDATE customers | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/accounts.py:187` | `write_account` | DELETE FROM customer_profile_requests | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/accounts.py:200` | `write_account` | INSERT INTO customer_profile_requests | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/bag_store.py:83` | `create_bag` | INSERT INTO carts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/bag_store.py:87` | `create_bag` | INSERT INTO carts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/bag_store.py:124` | `enter` | UPDATE cart_items | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/bag_store.py:128` | `enter` | UPDATE carts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/bag_store.py:136` | `add_units` | INSERT INTO cart_items | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/bag_store.py:196` | `remove_cart_line` | UPDATE cart_items | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/bag_store.py:213` | `update_cart_line` | UPDATE cart_items | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/bag_store.py:298` | `remove_wishlist_entry` | UPDATE wishlists | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/bag_store.py:307` | `set_saved` | INSERT INTO wishlists | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/bag_store.py:334` | `move_wishlist_entry` | UPDATE wishlists | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/catalog.py:528` | `waitlist` | INSERT INTO storefront_restock_requests | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/checkout_store.py:201` | `make_quote` | DELETE FROM checkout_quotes | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/checkout_store.py:205` | `make_quote` | INSERT INTO checkout_quotes | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/checkout_store.py:335` | `place_order` | INSERT INTO orders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/checkout_store.py:377` | `place_order` | INSERT INTO order_items | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/checkout_store.py:393` | `place_order` | INSERT INTO checkout_reservations | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/checkout_store.py:397` | `place_order` | UPDATE checkout_quotes | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/checkout_store.py:403` | `place_order` | UPDATE cart_items | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/holdings.py:161` | `hide_gift` | UPDATE order_items | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/holdings.py:236` | `update` | UPDATE holdings | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/home.py:126` | `delete` | UPDATE profiles | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/home.py:133` | `delete` | UPDATE profile_groups | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/home.py:175` | `update` | UPDATE profiles | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/home.py:201` | `delete` | UPDATE profiles | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/home.py:347` | `update` | INSERT INTO preferences | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/home_store.py:117` | `restore_profile` | UPDATE profiles | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/home_store.py:166` | `insert_group` | INSERT INTO profile_groups | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/home_store.py:186` | `move_group` | UPDATE profile_groups | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/home_store.py:226` | `set_default` | UPDATE addresses | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/home_store.py:233` | `set_default` | UPDATE addresses | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/home_store.py:256` | `persist_address` | UPDATE addresses | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/home_store.py:264` | `persist_address` | INSERT INTO addresses | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/home_store.py:283` | `remove_address` | UPDATE addresses | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/order_views.py:31` | `claim_local_orders` | UPDATE orders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/orders.py:197` | `holding` | UPDATE orders | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/readings.py:175` | `update` | UPDATE profiles | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/readings.py:232` | `create` | SQLAlchemy update | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/readings.py:363` | `recalc` | SQLAlchemy update | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/readings.py:427` | `claim_once` | UPDATE profiles | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/readings.py:436` | `claim_once` | UPDATE readings | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/readings.py:442` | `claim_once` | UPDATE guest_readings | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/readings_store.py:140` | `create_profile` | INSERT INTO profiles | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/readings_store.py:168` | `store_birth` | INSERT INTO births | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/readings_store.py:210` | `take_attempt` | INSERT INTO recalc_counters | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/readings_store.py:222` | `retire_reading` | UPDATE readings | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/readings_store.py:241` | `store_reading` | INSERT INTO readings | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/readings_store.py:286` | `register_guest` | INSERT INTO guest_readings | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/receipts.py:13` | `once` | DELETE FROM reading_requests | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/storefront/receipts.py:34` | `once` | INSERT INTO reading_requests | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/tasks/__init__.py:202` | `purge_expired_aftersale_evidence` | DELETE FROM aftersale_evidence | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/tasks/__init__.py:262` | `clear_expired_packing_evidence` | UPDATE shipments | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/tasks/__init__.py:424` | `_evaluate_operational_reminders` | INSERT INTO alerts | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |
| `app/tasks/__init__.py:515` | `shopify_webhook` | UPDATE webhook_events | 非管理工具员工主入口/系统派生写入，留后续核对与接入 |

共 237 个静态候选位置。非员工入口及动态调用链仍须后续按业务模块接入和交叉审核；内部辅助写入由所属业务事件关联，不宣称逐字段全覆盖。
