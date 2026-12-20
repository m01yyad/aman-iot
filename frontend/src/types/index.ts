// Types mirroring the backend payloads (see backend/app/services/tracking_engine.py).

export type Mode = "hardware" | "simulation";

export type TrackingStatus =
  | "no_receivers"
  | "system_fault"
  | "searching"
  | "tracking"
  | "partial"
  | "stale"
  | "signal_lost";

export type Zone = "near_a" | "near_b" | "near_c" | "overlap" | "coverage_a" | "coverage_b" | "coverage_c" | "unknown";
export type Quality = "good" | "moderate" | "low" | "unavailable";
export type Freshness = "fresh" | "stale" | "lost" | "none";
export type LinkState = "offline" | "connecting" | "online" | "silent" | "error";

export interface StationView {
  station_id: string;
  name: string;
  map_x: number;
  map_y: number;
  link_state: LinkState;
  link_message: string | null;
  port: string | null;
  online: boolean;
  raw_rssi: number | null;
  smoothed_rssi: number | null;
  distance_m: number | null;
  std_db: number | null;
  age_s: number | null;
  freshness: Freshness;
  last_detection: number | null;
  last_scan: number | null;
  detections: number;
  not_detected: number;
  rejected_outliers: number;
  last_reject_reason?: string | null;
  /** Rolling median of the accepted samples (before EMA). */
  median_rssi?: number | null;
  /** Calibrated level: filtered RSSI minus this station's 1 m reference. */
  level_db?: number | null;
  /** Detections per second over the last 5 s. */
  rate_hz?: number;
  outlier_limit_db?: number | null;
  rssi_at_1m: number;
  path_loss_exponent: number;
  calibrated: boolean;
  coverage_radius_m: number;
  is_pair_member: boolean;
  /** A and B always; an extra station (e.g. laptop Bluetooth) only while it has a live link. */
  in_use: boolean;
  zone_letter: "a" | "b" | "c" | null;
}

export interface EstimateView {
  t: number;
  rel: number;
  x: number | null;
  y: number | null;
  distance_from_a_m: number;
  sigma_rel: number | null;
  sigma_along_m: number | null;
  distance_a_m: number | null;
  distance_b_m: number | null;
  rssi_diff_db: number | null;
  zone: Zone;
  coverage_only: boolean;
  /** "2d" = trilateration from 3+ receivers; "line" = relative position on the A-B line. */
  method: "line" | "2d";
  sigma_xy_m: number | null;
  sigma_xy_units: number | null;
  distance_from_a_2d_m: number | null;
  residual_m: number | null;
  stations_used: string[] | null;
  /** Unsmoothed estimate (map units) and the distance between it and the marker. */
  raw_x?: number | null;
  raw_y?: number | null;
  lag_m?: number | null;
}

export interface StationSwitch {
  t: number;
  from: string | null;
  to: string;
  reason: string;
}

export interface SelectionView {
  station: string | null;
  certain: boolean;
  candidate: string | null;
  streak: number;
  confirm_cycles: number;
  margin_db: number;
  margin_now_db: number | null;
  reason: string;
  cycles: number;
  switches: StationSwitch[];
}

export interface MotionView {
  active: boolean;
  stationary: boolean;
  held_by_deadband: boolean;
  speed_limited: boolean;
  lag_m: number | null;
  spread_m: number | null;
}

export interface TrackingSnapshot {
  child_id: string;
  child_mac: string | null;
  status: TrackingStatus;
  detected: boolean;
  zone: Zone;
  nearest_station: string | null;
  nearest_certain: boolean;
  quality: Quality;
  quality_reasons: string[];
  estimate: EstimateView | null;
  last_known: EstimateView | null;
  last_zone: { t: number; zone: Zone } | null;
  coverage: { station_id: string; distance_m: number | null } | null;
  last_seen: number | null;
  seconds_since_seen: number | null;
  trail: { t: number; rel: number; x: number; y: number }[];
  pair: string[];
  zone_stations: { a?: string; b?: string; c?: string };
  localization: "line" | "2d" | null;
  can_locate_2d: boolean;
  physical_distance_m: number;
  operational_receivers: number;
  total_receivers: number;
  degraded: boolean;
  stations: StationView[];
  selection?: SelectionView;
  motion?: MotionView;
  fresh_timeout_s: number;
  lost_timeout_s: number;
  mode: Mode;
}

export interface Hint {
  level: "info" | "warning" | "error";
  text: string;
}

export interface PortDiagnostics {
  port: string;
  state: "connecting" | "connected" | "retrying" | "stopped";
  message: string | null;
  hint: string | null;
  expected_station: string | null;
  identified_station: string | null;
  identified_via: string | null;
  effective_station: string | null;
  conflict: string | null;
  connected_since: number | null;
  uptime_s: number | null;
  last_rx: number | null;
  last_line: string | null;
  last_detection: { t: number; rssi: number; mac: string; station: string } | null;
  counters: Record<string, number>;
  scan_rate_hz: number;
  hints: Hint[];
  raw_log?: { t: number; line: string }[];
  parsed_log?: { t: number; kind: string; station: string | null; rssi: number | null; mac: string | null; reason: string | null }[];
}

export interface LaptopScannerStatus {
  station_id: string;
  running: boolean;
  state: LinkState;
  message: string;
  window_s: number;
  windows: number;
  detections: number;
  advertisements: number;
  last_rssi: number | null;
  last_detection: number | null;
  last_address: string | null;
}

export interface ActiveReport {
  id: number;
  child_name: string;
  child_code: string;
  device_name: string | null;
  device_mac: string | null;
}

export interface CalibrationStatus {
  station_id: string;
  mode: Mode;
  kind: "reference_1m" | "path_loss";
  distance_m: number;
  status: "collecting" | "complete" | "cancelled" | "applied";
  target_samples: number;
  count: number;
  progress: number;
  samples: number[];
  stats: { median: number; mean: number; std_db: number; min: number; max: number } | null;
  quality: "good" | "fair" | "poor" | "insufficient";
  warnings: string[];
  elapsed_s: number;
  proposed: { rssi_at_1m?: number; path_loss_exponent?: number } | null;
}

export interface SimulationState {
  child_x: number | null;
  child_y: number | null;
  true_rel: number | null;
  true_distances_m: Record<string, number | null>;
  transmitter_on: boolean;
  disconnected: string[];
  noise_db: number;
  autowalk: boolean;
  rssi_at_1m: number;
  path_loss_exponent: number;
}

export interface StateMessage {
  type: "state";
  mode: Mode;
  server_time: number;
  tracking: TrackingSnapshot;
  receivers: { has_receivers: boolean; ports: PortDiagnostics[]; laptop_scanner?: LaptopScannerStatus | null };
  active_reports: ActiveReport[];
  calibration: CalibrationStatus | null;
  evaluation: { collection: EvalCollection | null; trial: LatencyTrial | null };
  simulation: SimulationState | null;
}

export interface Measurement {
  station_id: string;
  t: number;
  raw: number;
  smoothed: number;
  accepted?: boolean;
  distance_m?: number | null;
}

export interface ActivityEvent {
  id?: number;
  ts: number;
  mode: Mode;
  event_type: string;
  severity: "info" | "success" | "warning" | "critical";
  station_id: string | null;
  device?: string | null;
  zone: Zone | null;
  rssi: number | null;
  message: string;
  details?: Record<string, unknown> | null;
}

export interface AlertEvent {
  id?: number;
  ts: number;
  mode: Mode;
  report_id: number;
  child_name: string;
  child_code: string;
  alert_type: "child_detected" | "redetected" | "zone_update" | "signal_lost";
  severity: "critical" | "warning" | "info";
  station_id: string | null;
  zone: Zone | null;
  message: string;
  prominent: boolean;
  position: { x: number | null; y: number | null } | null;
}

export interface EvalCollection {
  run_id: number;
  true_distance_m: number;
  target: number;
  count: number;
}

export interface LatencyTrial {
  id: number;
  trial_type: "detection" | "signal_loss" | "reconnection";
  station_id: string | null;
  started_at: number;
  completed_at?: number | null;
  latency_s?: number | null;
  status?: string;
  mode: Mode;
}

export interface Station {
  id: string;
  display_name: string;
  map_x: number;
  map_y: number;
  rssi_at_1m: number;
  path_loss_exponent: number;
  calibrated: boolean;
  calibrated_at: number | null;
  coverage_radius_m: number;
}

export interface Device {
  id: number;
  device_name: string;
  mac_address: string | null;
  service_uuid: string | null;
  description: string | null;
  created_at: number;
}

export interface Child {
  id: number;
  child_code: string;
  display_name: string;
  age: number | null;
  clothing: string | null;
  notes: string | null;
  ble_device_id: number | null;
  device_name: string | null;
  active_report_id: number | null;
  has_face?: boolean;
  created_at: number;
  updated_at: number;
}

export interface Report {
  id: number;
  child_id: number;
  child_name: string | null;
  child_code: string | null;
  child_age: number | null;
  child_clothing: string | null;
  device_name: string | null;
  mode: Mode;
  status: "active" | "recovered" | "closed";
  note: string | null;
  last_seen_location: string | null;
  last_known_zone: Zone | null;
  last_detected_at: number | null;
  detection_count: number;
  created_at: number;
  recovered_at: number | null;
  closed_at: number | null;
  resolution_note: string | null;
  alerts?: { id: number; ts: number; alert_type: string; severity: string; station_id: string | null; zone: Zone | null; message: string }[];
  detections?: { id: number; ts: number; event_type: string; zone: Zone | null; station_id: string | null; message: string }[];
}

export interface PortInfo {
  device: string;
  description: string;
  hwid?: string;
  manufacturer?: string | null;
  usb_chip?: string | null;
  likely_esp32?: boolean;
  selected: boolean;
  expected_station: string | null;
  worker: PortDiagnostics | null;
  missing?: boolean;
}

export interface RuntimeSettings {
  operating_mode: Mode;
  ema_alpha: number;
  median_window: number;
  outlier_db: number;
  outlier_mad_k: number;
  switch_margin_db: number;
  switch_confirm_cycles: number;
  position_alpha: number;
  position_deadband_m: number;
  max_speed_mps: number;
  stationary_spread_m: number;
  stationary_rssi_db: number;
  stationary_window_s: number;
  settings_version?: number;
  fresh_timeout_s: number;
  lost_timeout_s: number;
  station_silence_timeout_s: number;
  zone_threshold_db: number;
  zone_hysteresis_db: number;
  zone_confirm_count: number;
  trail_length: number;
  baud_rate: number;
  identify_on_connect: boolean;
  auto_connect_saved_ports: boolean;
  selected_ports: { port: string; expected_station: string | null }[];
  target_mac: string | null;
  laptop_scanner_enabled: boolean;
  laptop_scan_window_s: number;
  child_ble_name: string;
  enable_2d: boolean;
  alert_cooldown_s: number;
  retention_days: number;
  persist_measurements: boolean;
  camera_zone: string;
}
