CREATE DATABASE IF NOT EXISTS llm_observability;

CREATE TABLE IF NOT EXISTS llm_observability.llm_events
(
    event_id UUID,
    ts DateTime64(3, 'UTC'),
    tenant_id LowCardinality(String),
    tenant_tier LowCardinality(String),
    user_id String,
    api_key_id String,
    model LowCardinality(String),
    model_context_limit UInt32,
    provider LowCardinality(String),
    endpoint LowCardinality(String),
    region LowCardinality(String),
    status_code UInt16,
    error_type Nullable(String),
    input_tokens UInt32,
    output_tokens UInt32,
    cached_tokens UInt32,
    ttft_ms Float64,
    total_latency_ms Float64,
    tokens_per_second Float64,
    inter_token_latency_ms_p95 Float64,
    cost_usd Float64,
    stream UInt8,
    finish_reason LowCardinality(String),
    tool_calls_count UInt16,
    tool_calls_succeeded UInt16,
    attempt_number UInt8,
    fallback_from_model Nullable(String),
    client_app LowCardinality(String),
    context_utilization Float64 MATERIALIZED
        if(model_context_limit > 0,
           (input_tokens + output_tokens) / model_context_limit,
           0)
)
ENGINE = MergeTree
PARTITION BY toYYYYMMDD(ts)
ORDER BY (toDate(ts), tenant_id, model, ts)
TTL toDateTime(ts) + INTERVAL 30 DAY
SETTINGS index_granularity = 8192;
