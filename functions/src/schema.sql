CREATE TABLE IF NOT EXISTS measurements (
    sensor_id        text             NOT NULL,
    measured_at      timestamptz      NOT NULL,
    sensor_type      text             NOT NULL,
    value            double precision NOT NULL,
    unit             text             NOT NULL,
    normalized_value double precision NOT NULL,
    normalized_unit  text             NOT NULL,
    delta            double precision,
    is_anomaly       boolean          NOT NULL DEFAULT false,
    anomaly_reason   text,
    lat              double precision NOT NULL,
    lon              double precision NOT NULL,
    object_key       text,
    received_at      timestamptz      NOT NULL DEFAULT now(),
    CONSTRAINT measurements_pkey PRIMARY KEY (sensor_id, measured_at),
    CONSTRAINT measurements_type_chk CHECK (sensor_type IN ('temperature', 'humidity', 'light', 'camera'))
);

CREATE INDEX IF NOT EXISTS idx_measurements_type_time ON measurements (sensor_type, measured_at DESC);

CREATE INDEX IF NOT EXISTS idx_measurements_anomalies ON measurements (measured_at DESC) WHERE is_anomaly;
