# sd / buysd 访问统计服务

给 `sd`（sd.blctek.com）和 `buysd`（buysd.blctek.com）提供访问统计：

- 记录：访问时间、服务、路径、来源 IP；
- 来源 IP 从 `X-Real-IP` / `X-Forwarded-For` 读取；
- 排除 `127.0.0.1` / `::1`；
- 数据存 PostgreSQL 18；
- 提供按服务、时间段筛选的面板，可按路径或 IP 聚合；
- 不记录 query、Cookie、请求体，不接触文件内容。

## 目录

```text
analytics/
├── app.py                       # FastAPI 应用：采集、面板、JSON API
├── logic.py                     # IP/服务/syslog 纯逻辑
├── schema.sql                   # 数据库表/index
├── templates/dashboard.html     # 无外部 CDN 的面板
├── tests/test_logic.py          # 不依赖数据库的单元测试
├── Dockerfile
├── docker-compose.yaml          # postgres:18 + analytics
├── .env.example
├── nginx-analytics.conf         # http 块：log_format
└── nginx-server-snippet.conf    # server 块：access_log
```

## 架构

```text
sd / buysd
    │
    ▼
Nginx（反向代理）
    │  access_log syslog UDP 127.0.0.1:5514
    ▼
analytics（本服务）
    │  批量写入
    ▼
PostgreSQL 18（Docker volume）

浏览器 ──SSH 隧道/内网──> 127.0.0.1:8791 面板
```

不需要改 sd/buysd 的业务代码：统计由 Nginx access log 采集。

## 启动

```bash
cd Sanitized_Data/analytics
cp .env.example .env
# 修改 .env 里的 POSTGRES_PASSWORD；可选设置 ANALYTICS_USER/PASSWORD

docker compose up -d --build
docker compose ps
curl -s http://127.0.0.1:8791/healthz
```

面板默认只绑定本机：

```text
http://127.0.0.1:8791/
```

在远程服务器上建议用 SSH 隧道查看：

```bash
ssh -L 8791:127.0.0.1:8791 user@server
# 本地浏览器打开 http://127.0.0.1:8791/
```

不要直接对公网开放 8791/5514。

## Nginx 接入

### 1. http 块

把 `nginx-analytics.conf` 里的 `log_format` 放进 `http {}`：

```nginx
log_format analytics '$time_iso8601|$host|$uri|$remote_addr|$http_x_real_ip|$http_x_forwarded_for';
```

### 2. sd / buysd 的 server 块

分别在两个 server 里加：

```nginx
access_log syslog:server=127.0.0.1:5514,nohostname,tag=sd,severity=info analytics;
```

```nginx
access_log syslog:server=127.0.0.1:5514,nohostname,tag=buysd,severity=info analytics;
```

然后：

```bash
nginx -t && systemctl reload nginx
```

说明：

- `$host` 用于识别 `sd` / `buysd`；
- `$uri` 是路径，不含 query；
- `$remote_addr` 只作为兜底；
- 真正客户 IP 从 `X-Real-IP` / `X-Forwarded-For` 提取；
- 如果 Nginx 在 Docker 容器里，把 `server=127.0.0.1` 改成宿主机网关地址。

### 来源 IP 规则

按顺序取：

1. `X-Real-IP`；
2. `X-Forwarded-For` 从左到右第一个非回环地址；
3. `$remote_addr` 兜底。

`127.0.0.1`、`::1`、非法值都不计数；统计里显示为“未知”。

## 面板

- 服务筛选：全部 / sd / buysd；
- 开始/结束时间；
- 统计维度：按路径 / 按来源 IP；
- 显示条数；
- 总访问、独立 IP、独立路径、服务分布、每日趋势。

默认查询最近 7 天，时间按 `Asia/Shanghai` 展示。

如需通过 Nginx 暴露面板，**必须加认证**；示例见 `nginx-server-snippet.conf` 末尾注释。也可以使用应用自带的 Basic：

```env
ANALYTICS_USER=admin
ANALYTICS_PASSWORD=...
```

## HTTP 采集（可选）

除了 Nginx syslog，也可以显式调用：

```bash
curl -X POST http://127.0.0.1:8791/collect \
  -H 'Content-Type: application/json' \
  -H 'X-Real-IP: 203.0.113.10' \
  -d '{"service":"sd","path":"/foo"}'
```

或：

```bash
curl 'http://127.0.0.1:8791/collect?service=buysd&path=/order.html' \
  -H 'X-Forwarded-For: 203.0.113.20, 127.0.0.1'
```

`/collect` 不要求登录（默认只绑本机），正式环境不要直接暴露。

## JSON API

```text
GET /api/stats?service=all&start=2026-11-01T00:00&end=2026-11-20T00:00&group=path&limit=50
GET /api/stats?service=buysd&group=ip
```

返回：

```json
{
  "total": {"visits": 123, "unique_ips": 45, "unique_paths": 18},
  "by_service": [{"service": "sd", "visits": 80}],
  "rows": [{"label": "/", "visits": 40, "unique_ips": 20, "unique_paths": 1}],
  "daily": [{"day": "2026-11-19", "visits": 100}],
  "group": "path",
  "start": "...",
  "end": "..."
}
```

## 测试

纯逻辑测试不需要 Postgres：

```bash
cd Sanitized_Data
python -X utf8 -m unittest discover -s analytics/tests -p 'test_*.py' -v
```

## 数据管理

- Postgres 数据在 Docker volume `sd-analytics_analytics_pgdata`；
- 备份：

```bash
docker exec sd-analytics-postgres pg_dump -U analytics sd_analytics > analytics-$(date +%F).sql
```

- 访问日志只保留路径和 IP，不含 query；如需要保留更久，自行加定时清理：

```sql
DELETE FROM access_events WHERE occurred_at < now() - interval '90 days';
```

## 故障排查

### 面板没有数据

```bash
docker compose logs -f analytics
```

检查：

- Nginx `access_log` 是否生效；
- UDP 5514 是否可达（Nginx 容器 vs 宿主机）；
- `docker compose ps` 是否 healthy；
- 直接 `curl /collect` 测试写入。

### 来源 IP 全是“未知”

确认 Nginx 确实传了：

```nginx
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
```

如果 Nginx 前面还有一层 CDN/负载均衡，要保证它透传 `X-Forwarded-For`。

### 端口冲突

修改 `.env` 中：

```text
ANALYTICS_PORT=8792
SYSLOG_PORT=5515
POSTGRES_PORT=5434
```

同时同步 Nginx `access_log` 的 syslog 端口。
