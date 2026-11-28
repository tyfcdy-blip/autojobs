# M1A 接入与设备监控接口约定

日期 2026-11-20。协议版本 `0.1`。本轮使用两个独立 admin 账号，用户已确认；不提供非管理员角色、远程任务命令、上传或钉钉接口。所有时间为 UTC ISO 8601；服务器时间决定连接状态。错误统一为 `{"error":{"code":"...","message":"安全的简体中文说明"}}`，不得返回输入密码、令牌、堆栈或连接串。

## 浏览器接口

Cookie 名 `autojobs_session`，HttpOnly、SameSite=Lax；生产 Secure，loopback 开发显式关闭。无 CORS 通配；所有浏览器写请求要求允许的 Origin 和 `application/json`，登录之外还要求 `X-CSRF-Token`。CSRF 值由当前随机会话 Cookie 的域分隔 SHA-256 派生，经同源登录/session JSON 返回，页面仅保存在内存。账号角色都为 admin；账号由交互 CLI 创建，没有默认密码。成功登录返回新会话并撤销同浏览器旧会话。

| 方法与路径 | 输入 | 输出 |
| --- | --- | --- |
| POST `/api/auth/login` | `{username,password}` | 200 `{user:{id,username,role:"admin"},csrf_token}` + Cookie |
| GET `/api/auth/session` | Cookie | 200 同上；不存在/过期 401 |
| POST `/api/auth/logout` | `{}` + Cookie/CSRF | 204；数据库会话撤销，Cookie 删除 |
| GET `/api/overview` | Cookie | 200 `{devices_total,devices_online,devices_offline,devices_busy,devices_needs_attention}`；只统计未撤销设备 |
| GET `/api/devices?page=1&page_size=20` | Cookie；page≥1，1≤page_size≤100 | 200 `{items:DeviceSummary[],total,page,page_size,heartbeat_interval_seconds,offline_after_seconds}`，只列未撤销设备；稳定按 created_at/id 排序 |
| GET `/api/devices/{device_id}` | Cookie | 200 `DeviceSummary`，包括已撤销记录；不存在404 |
| POST `/api/devices/pairing-codes` | `{name}` + Cookie/CSRF；名称1–80字符，去首尾空白 | 201 `{code,expires_at,device_name}`；10分钟有效，明文只在本次返回 |
| POST `/api/devices/{device_id}/revoke` | `{}` + Cookie/CSRF | 200 `DeviceSummary`；重复撤销幂等；不终止电脑上的本地任务 |

`devices_needs_attention` 统计未撤销设备中离线、worker 离线或 `reconciling` 的电脑；正常忙碌不计入。一台电脑只计一次，这是监控提醒数量，不代表已发送通知。

`DeviceSummary`：

```typescript
type DeviceSummary = {
  id: string; name: string;
  created_at: string; last_seen_at: string | null; revoked_at: string | null;
  online: boolean; worker_online: boolean;
  availability: 'idle' | 'busy' | 'reconciling' | 'unknown';
  machine: MachineInfo;
  last_active_run: ActiveRun | null;
  last_sequence: number;
};
type MachineInfo = {
  hostname: string; os_version: string; python_version: string; agent_version: string;
};
type ActiveRun = {
  run_id: string; task_id: string;
  state: 'starting' | 'running' | 'stopping' | 'reconciling';
};
```

`online` 由最后一次新心跳是否在阈值内决定，撤销设备恒为 false。`worker_online` 为有效在线心跳下的实际 worker 在线状态。只有 online 且 worker_online 时 availability 才可为空闲/忙碌/待核实；失联或 worker 不在线时为 unknown。失联保留 last_active_run；worker 离线且报告 null 也不清掉既有活动记录。只有 worker 在线且明确报告 null 才清空最后活动，表示本机账本无活动任务。UI 不把任何心跳解读为业务成功。

## 执行端接口

只有注册使用一次性配对码；其余使用 `Authorization: Bearer <device_token>`。不接受浏览器 Cookie 代替设备认证，不接受设备指定另一个目标 ID。设备令牌/配对码仅存高熵值 SHA-256；比较/消费在事务内执行。

| 方法与路径 | 输入 | 输出 |
| --- | --- | --- |
| POST `/api/agent/register` | `{pairing_code,machine:MachineInfo}` | 201 `{device_id,device_token,device_name,heartbeat_interval_seconds,offline_after_seconds}` |
| GET `/api/agent/self` | Bearer | 200 `{device_id,device_name,last_sequence,heartbeat_interval_seconds,offline_after_seconds}` |
| POST `/api/agent/heartbeat` | Bearer + `Heartbeat` | 200 `{accepted_sequence,received_at,heartbeat_interval_seconds}` |

`Heartbeat` 为 `{protocol_version:"0.1",sequence,worker_online,active_run:ActiveRun|null,machine:MachineInfo}`。序号为 1 到 2^53−1 的整数，兼容浏览器安全整数；未知字段拒绝。machine 字符串有长度限制且不含控制字符。active_run 仅含标识和活动状态，不含业务结果、完整日志、Python 路径、账号或 Cookie。

第一次注册和设备摘要使用 `packages/protocol` 中共享 Pydantic 模型，agent 与 backend 不各写一套规则。相同序号与规范化请求内容摘要完全一致时回原确认，不刷新 last_seen_at；旧序号或同号不同内容返回 409 `HEARTBEAT_CONFLICT`。失效/撤销设备返回 401 `DEVICE_UNAUTHORIZED`。非法/过期/已消费配对码统一 400 `PAIRING_INVALID`，不泄露原因细分。无登录401、CSRF/Origin错误403、登录限速429、非法结构422。

agent 启动及上报失败后读取服务器 last_sequence，取本地持久序号和服务器值的较大者；每次新心跳先原子保存序号再发送。失败恢复时采集当前快照并分配新序号，不把断网前缓存的空闲状态作为新观测补发。同一序号内容永不修改；后端仍可确认完全相同的请求重放。响应超时不触发本地任务重跑。网络客户端禁重定向，非 loopback 只允许 HTTPS；不关闭证书验证。

## 默认值与状态边界

心跳15秒、失联60秒、配对码600秒、会话12小时为本轮可配置工程默认。默认请求最大64KiB、连接5秒/读10秒；后台重连有间隔且不阻塞本地监督。数据库用 PostgreSQL；注册与心跳使用行锁/唯一约束保证重复与竞争行为。真实部署、日志保留和生产限流策略仍需后续环境评审。
