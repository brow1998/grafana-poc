-- Cost by tenant per minute
CREATE TABLE IF NOT EXISTS llm_observability.mv_cost_by_tenant_1m
(
    minute DateTime,
    tenant_id LowCardinality(String),
    tenant_tier LowCardinality(String),
    requests UInt64,
    cost_usd Float64,
    input_tokens UInt64,
    output_tokens UInt64
)
ENGINE = SummingMergeTree
PARTITION BY toYYYYMMDD(minute)
ORDER BY (minute, tenant_id, tenant_tier);

CREATE MATERIALIZED VIEW IF NOT EXISTS llm_observability.mv_cost_by_tenant_1m_mv
TO llm_observability.mv_cost_by_tenant_1m
AS SELECT
    toStartOfMinute(ts) AS minute,
    tenant_id,
    tenant_tier,
    count() AS requests,
    sum(cost_usd) AS cost_usd,
    sum(input_tokens) AS input_tokens,
    sum(output_tokens) AS output_tokens
FROM llm_observability.llm_events
GROUP BY minute, tenant_id, tenant_tier;

-- Latency by model per minute
CREATE TABLE IF NOT EXISTS llm_observability.mv_latency_by_model_1m
(
    minute DateTime,
    model LowCardinality(String),
    provider LowCardinality(String),
    stream UInt8,
    requests UInt64,
    latency_p50 AggregateFunction(quantile(0.5), Float64),
    latency_p95 AggregateFunction(quantile(0.95), Float64),
    latency_p99 AggregateFunction(quantile(0.99), Float64),
    ttft_p50 AggregateFunction(quantile(0.5), Float64),
    ttft_p95 AggregateFunction(quantile(0.95), Float64),
    tps_avg AggregateFunction(avg, Float64)
)
ENGINE = AggregatingMergeTree
PARTITION BY toYYYYMMDD(minute)
ORDER BY (minute, model, provider, stream);

CREATE MATERIALIZED VIEW IF NOT EXISTS llm_observability.mv_latency_by_model_1m_mv
TO llm_observability.mv_latency_by_model_1m
AS SELECT
    toStartOfMinute(ts) AS minute,
    model,
    provider,
    stream,
    count() AS requests,
    quantileState(0.5)(total_latency_ms) AS latency_p50,
    quantileState(0.95)(total_latency_ms) AS latency_p95,
    quantileState(0.99)(total_latency_ms) AS latency_p99,
    quantileState(0.5)(ttft_ms) AS ttft_p50,
    quantileState(0.95)(ttft_ms) AS ttft_p95,
    avgState(tokens_per_second) AS tps_avg
FROM llm_observability.llm_events
WHERE status_code = 200
GROUP BY minute, model, provider, stream;

-- Errors by type per minute
CREATE TABLE IF NOT EXISTS llm_observability.mv_errors_by_type_1m
(
    minute DateTime,
    error_type LowCardinality(String),
    status_code UInt16,
    provider LowCardinality(String),
    region LowCardinality(String),
    count UInt64
)
ENGINE = SummingMergeTree
PARTITION BY toYYYYMMDD(minute)
ORDER BY (minute, error_type, status_code, provider, region);

CREATE MATERIALIZED VIEW IF NOT EXISTS llm_observability.mv_errors_by_type_1m_mv
TO llm_observability.mv_errors_by_type_1m
AS SELECT
    toStartOfMinute(ts) AS minute,
    ifNull(error_type, 'none') AS error_type,
    status_code,
    provider,
    region,
    count() AS count
FROM llm_observability.llm_events
WHERE status_code >= 400 OR error_type IS NOT NULL
GROUP BY minute, error_type, status_code, provider, region;

-- Tokens by region per minute
CREATE TABLE IF NOT EXISTS llm_observability.mv_tokens_by_region_1m
(
    minute DateTime,
    region LowCardinality(String),
    model LowCardinality(String),
    input_tokens UInt64,
    output_tokens UInt64,
    cached_tokens UInt64,
    requests UInt64
)
ENGINE = SummingMergeTree
PARTITION BY toYYYYMMDD(minute)
ORDER BY (minute, region, model);

CREATE MATERIALIZED VIEW IF NOT EXISTS llm_observability.mv_tokens_by_region_1m_mv
TO llm_observability.mv_tokens_by_region_1m
AS SELECT
    toStartOfMinute(ts) AS minute,
    region,
    model,
    sum(input_tokens) AS input_tokens,
    sum(output_tokens) AS output_tokens,
    sum(cached_tokens) AS cached_tokens,
    count() AS requests
FROM llm_observability.llm_events
GROUP BY minute, region, model;

-- Token economics per minute
CREATE TABLE IF NOT EXISTS llm_observability.mv_token_economics_1m
(
    minute DateTime,
    model LowCardinality(String),
    provider LowCardinality(String),
    tenant_tier LowCardinality(String),
    requests UInt64,
    input_tokens UInt64,
    output_tokens UInt64,
    cached_tokens UInt64,
    cost_usd Float64
)
ENGINE = SummingMergeTree
PARTITION BY toYYYYMMDD(minute)
ORDER BY (minute, model, provider, tenant_tier);

CREATE MATERIALIZED VIEW IF NOT EXISTS llm_observability.mv_token_economics_1m_mv
TO llm_observability.mv_token_economics_1m
AS SELECT
    toStartOfMinute(ts) AS minute,
    model,
    provider,
    tenant_tier,
    count() AS requests,
    sum(input_tokens) AS input_tokens,
    sum(output_tokens) AS output_tokens,
    sum(cached_tokens) AS cached_tokens,
    sum(cost_usd) AS cost_usd
FROM llm_observability.llm_events
GROUP BY minute, model, provider, tenant_tier;

-- Finish reasons per minute
CREATE TABLE IF NOT EXISTS llm_observability.mv_finish_reasons_1m
(
    minute DateTime,
    model LowCardinality(String),
    finish_reason LowCardinality(String),
    count UInt64
)
ENGINE = SummingMergeTree
PARTITION BY toYYYYMMDD(minute)
ORDER BY (minute, model, finish_reason);

CREATE MATERIALIZED VIEW IF NOT EXISTS llm_observability.mv_finish_reasons_1m_mv
TO llm_observability.mv_finish_reasons_1m
AS SELECT
    toStartOfMinute(ts) AS minute,
    model,
    finish_reason,
    count() AS count
FROM llm_observability.llm_events
WHERE status_code = 200
GROUP BY minute, model, finish_reason;

-- Attempts / retries / fallbacks per minute
CREATE TABLE IF NOT EXISTS llm_observability.mv_attempts_1m
(
    minute DateTime,
    model LowCardinality(String),
    attempt_number UInt8,
    fallback_from_model LowCardinality(String),
    requests UInt64,
    successes UInt64
)
ENGINE = SummingMergeTree
PARTITION BY toYYYYMMDD(minute)
ORDER BY (minute, model, attempt_number, fallback_from_model);

CREATE MATERIALIZED VIEW IF NOT EXISTS llm_observability.mv_attempts_1m_mv
TO llm_observability.mv_attempts_1m
AS SELECT
    toStartOfMinute(ts) AS minute,
    model,
    attempt_number,
    ifNull(fallback_from_model, '') AS fallback_from_model,
    count() AS requests,
    countIf(status_code = 200) AS successes
FROM llm_observability.llm_events
GROUP BY minute, model, attempt_number, fallback_from_model;

-- Context utilization histogram state per minute
CREATE TABLE IF NOT EXISTS llm_observability.mv_context_util_1m
(
    minute DateTime,
    model LowCardinality(String),
    util_hist AggregateFunction(histogram(20), Float64)
)
ENGINE = AggregatingMergeTree
PARTITION BY toYYYYMMDD(minute)
ORDER BY (minute, model);

CREATE MATERIALIZED VIEW IF NOT EXISTS llm_observability.mv_context_util_1m_mv
TO llm_observability.mv_context_util_1m
AS SELECT
    toStartOfMinute(ts) AS minute,
    model,
    histogramState(20)(context_utilization) AS util_hist
FROM llm_observability.llm_events
WHERE status_code = 200 AND model_context_limit > 0
GROUP BY minute, model;
