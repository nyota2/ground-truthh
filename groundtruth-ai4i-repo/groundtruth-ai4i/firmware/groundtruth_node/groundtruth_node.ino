/*
 * GroundTruth — Field Sensor Node (NODE-01)
 * AI4I 2026 · Track 1: Data · Team GroundTruth
 *
 * Logs one record per 15 minutes (96/day) to SD (offline-first),
 * then opportunistically syncs to the ingest server over Wi-Fi/GSM.
 * No credentials are committed — see config.h.example.
 *
 * Sensors:
 *   Capacitive soil moisture  -> ADC (GPIO 34)
 *   DS18B20 soil temperature  -> OneWire (GPIO 4)
 *   DHT22 air temp / humidity -> GPIO 15
 *   BH1750 illuminance        -> I2C (0x23)
 *   BMP280 pressure           -> I2C (0x76)
 *   Battery voltage           -> ADC (GPIO 35) via 2:1 divider
 *
 * Record schema: see dataset/schema/data_dictionary.csv
 */

#include <WiFi.h>
#include <Wire.h>
#include <SD.h>
#include <SPI.h>
#include <time.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <DHT.h>
#include <BH1750.h>
#include <Adafruit_BMP280.h>
#include "config.h"          // WIFI_SSID, WIFI_PASS, INGEST_URL, NODE_ID, PLOT_ID

#define PIN_SOIL      34
#define PIN_BATT      35
#define PIN_DS18B20    4
#define PIN_DHT       15
#define SD_CS          5

#define SAMPLE_INTERVAL_S  900      // 15 minutes -> 96 records/day
#define TZ_OFFSET_S       7200      // +02:00 Harare
#define BATT_RELIABLE_V    3.30     // reliability gate (validation_rules.json)

// Calibration — per-soil, from the two-point wet/dry procedure.
// These are site values for the CUT campus farm sandy loam.
#define SOIL_ADC_DRY    3120
#define SOIL_ADC_WET    1310

OneWire oneWire(PIN_DS18B20);
DallasTemperature soilTemp(&oneWire);
DHT dht(PIN_DHT, DHT22);
BH1750 lightMeter;
Adafruit_BMP280 bmp;

struct Record {
  char   record_id[32];
  char   timestamp[26];
  float  soil_moisture_pct;
  float  soil_temp_c;
  float  air_temp_c;
  float  humidity_pct;
  float  light_lux;
  float  pressure_hpa;
  float  battery_v;
  bool   valid;
};

// ISO 8601 with +02:00 offset — the format the ingest validator expects.
void isoTimestamp(char *out, size_t n) {
  time_t now = time(nullptr);
  struct tm t;
  localtime_r(&now, &t);
  strftime(out, n, "%Y-%m-%dT%H:%M:%S+02:00", &t);
}

void recordId(char *out, size_t n) {
  time_t now = time(nullptr);
  struct tm t;
  localtime_r(&now, &t);
  char stamp[20];
  strftime(stamp, sizeof(stamp), "%Y%m%dT%H%M", &t);
  snprintf(out, n, "%s-%s", PLOT_ID, stamp);
}

float readSoilMoisture() {
  long raw = 0;
  for (int i = 0; i < 16; i++) { raw += analogRead(PIN_SOIL); delay(5); }
  raw /= 16;
  float pct = 100.0f * (SOIL_ADC_DRY - raw) / (float)(SOIL_ADC_DRY - SOIL_ADC_WET);
  return pct;   // NOT clamped — out-of-range values are flagged, never silently corrected
}

float readBattery() {
  long raw = 0;
  for (int i = 0; i < 8; i++) { raw += analogRead(PIN_BATT); delay(2); }
  raw /= 8;
  return (raw / 4095.0f) * 3.3f * 2.0f;   // 2:1 divider
}

// Local sanity gate. The authoritative QC pass is tools/validate_ingest.py;
// the node only marks what it already knows to be out of physical range.
bool inRange(const Record &r) {
  if (r.soil_moisture_pct < 0   || r.soil_moisture_pct > 100)  return false;
  if (r.soil_temp_c       < 0   || r.soil_temp_c       > 60)   return false;
  if (r.air_temp_c        < -5  || r.air_temp_c        > 55)   return false;
  if (r.humidity_pct      < 0   || r.humidity_pct      > 100)  return false;
  if (r.light_lux         < 0   || r.light_lux         > 120000) return false;
  if (r.pressure_hpa      < 800 || r.pressure_hpa      > 1100) return false;
  if (r.battery_v         < BATT_RELIABLE_V)                   return false;
  return true;
}

void bufferToSD(const Record &r) {
  File f = SD.open("/buffer/sensor_readings.csv", FILE_APPEND);
  if (!f) return;
  if (f.size() == 0) {
    f.println("record_id,node_id,plot_id,timestamp,soil_moisture_pct,soil_temp_c,"
              "air_temp_c,humidity_pct,light_lux,pressure_hpa,battery_v,gps_lat,gps_lon,valid");
  }
  f.printf("%s,%s,%s,%s,%.1f,%.1f,%.1f,%.1f,%.0f,%.1f,%.2f,%.2f,%.2f,%s\n",
           r.record_id, NODE_ID, PLOT_ID, r.timestamp,
           r.soil_moisture_pct, r.soil_temp_c, r.air_temp_c, r.humidity_pct,
           r.light_lux, r.pressure_hpa, r.battery_v,
           PLOT_LAT, PLOT_LON, r.valid ? "true" : "false");
  f.close();
}

// Store-and-forward: the node never depends on connectivity to collect.
// Buffered rows are only cleared once the server acknowledges them.
void syncIfOnline() {
  if (WiFi.status() != WL_CONNECTED) {
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    for (int i = 0; i < 20 && WiFi.status() != WL_CONNECTED; i++) delay(500);
  }
  if (WiFi.status() != WL_CONNECTED) return;   // stay buffered, try next cycle
  // POST /buffer/sensor_readings.csv to INGEST_URL; truncate only on HTTP 200.
  // Implementation in firmware/lib/sync.cpp
}

void setup() {
  Serial.begin(115200);
  Wire.begin();
  analogReadResolution(12);

  soilTemp.begin();
  dht.begin();
  lightMeter.begin();
  bmp.begin(0x76);
  SD.begin(SD_CS);
  SD.mkdir("/buffer");

  WiFi.begin(WIFI_SSID, WIFI_PASS);
  configTime(TZ_OFFSET_S, 0, "pool.ntp.org");   // RTC discipline; falls back to onboard RTC offline
}

void loop() {
  Record r;
  recordId(r.record_id, sizeof(r.record_id));
  isoTimestamp(r.timestamp, sizeof(r.timestamp));

  soilTemp.requestTemperatures();
  r.soil_moisture_pct = readSoilMoisture();
  r.soil_temp_c       = soilTemp.getTempCByIndex(0);
  r.air_temp_c        = dht.readTemperature();
  r.humidity_pct      = dht.readHumidity();
  r.light_lux         = lightMeter.readLightLevel();
  r.pressure_hpa      = bmp.readPressure() / 100.0f;
  r.battery_v         = readBattery();
  r.valid             = inRange(r);

  bufferToSD(r);       // write first — collection must survive a failed sync
  syncIfOnline();

  esp_sleep_enable_timer_wakeup((uint64_t)SAMPLE_INTERVAL_S * 1000000ULL);
  esp_deep_sleep_start();
}
