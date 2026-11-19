-- 访问统计表：只记录时间、服务、路径、来源 IP，不记录 query、Cookie、请求体。
-- source_ip 使用 inet；无法从转发头得到公网 IP 时为 NULL（展示为“未知”）。
CREATE TABLE IF NOT EXISTS access_events (
    id          BIGSERIAL PRIMARY KEY,
    occurred_at TIMESTAMPTZ NOT NULL,
    service     TEXT NOT NULL,
    path        TEXT NOT NULL,
    source_ip   INET,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT access_events_service_check
        CHECK (service IN ('sd', 'buysd'))
);

CREATE INDEX IF NOT EXISTS access_events_time_idx
    ON access_events (occurred_at DESC);
CREATE INDEX IF NOT EXISTS access_events_service_time_idx
    ON access_events (service, occurred_at DESC);
CREATE INDEX IF NOT EXISTS access_events_service_path_time_idx
    ON access_events (service, path, occurred_at DESC);
CREATE INDEX IF NOT EXISTS access_events_service_ip_time_idx
    ON access_events (service, source_ip, occurred_at DESC);
