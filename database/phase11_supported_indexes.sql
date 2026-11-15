-- Phase 11 measured optional indexes; review against the recorded workload.
-- Source database was not modified. Apply only after confirming the recorded version/settings and workload.
CREATE INDEX p11_fact_pcp ON trade_flows (port_id,commodity_id,period_id);
CREATE INDEX p11_anomaly_abs ON flow_anomalies (is_anomaly,(ABS(anomaly_score)) DESC,forecast_id);
