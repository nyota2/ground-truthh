/*
 * GroundTruth — Crop Camera (CAM-01)
 * AI4I 2026 · Track 1: Data · Team GroundTruth
 *
 * Captures 12 daylight frames per day (hourly, 06:00–17:00) of a fixed
 * maize plot. Frames are written to SD and joined at ingest to the
 * nearest-in-time sensor record via linked_record_id.
 *
 * PRIVACY BY DESIGN (Appendix F / governance/anonymization_plan.md):
 *   The camera is fixed, angled down at the crop bed, framed to exclude
 *   people, paths and dwellings. Any frame that nonetheless contains a
 *   person is deleted at ingest and the deletion is logged.
 *   Filename carries no personal data. No audio is ever captured.
 */

#include "esp_camera.h"
#include <SD_MMC.h>
#include <WiFi.h>
#include <time.h>
#include "config.h"          // WIFI_SSID, WIFI_PASS, PLOT_ID

#define CAPTURE_START_HOUR   6
#define CAPTURE_END_HOUR    17     // 12 daylight frames/day
#define TZ_OFFSET_S       7200     // +02:00

// IMG-PLOTID-YYYYMMDDHH — matches data_dictionary.csv image_id pattern
void frameId(char *out, size_t n, const struct tm &t) {
  snprintf(out, n, "IMG-%s-%04d%02d%02d%02d", PLOT_ID,
           t.tm_year + 1900, t.tm_mon + 1, t.tm_mday, t.tm_hour);
}

// plotid_YYYYMMDD_HHMM.jpg — matches data_dictionary.csv filename pattern
void frameName(char *out, size_t n, const struct tm &t) {
  snprintf(out, n, "/raw/images/%s_%04d%02d%02d_%02d%02d.jpg", PLOT_ID_LC,
           t.tm_year + 1900, t.tm_mon + 1, t.tm_mday, t.tm_hour, t.tm_min);
}

void captureFrame() {
  time_t now = time(nullptr);
  struct tm t;
  localtime_r(&now, &t);

  if (t.tm_hour < CAPTURE_START_HOUR || t.tm_hour > CAPTURE_END_HOUR) return;

  camera_fb_t *fb = esp_camera_fb_get();
  if (!fb) return;

  char path[64], id[32];
  frameName(path, sizeof(path), t);
  frameId(id, sizeof(id), t);

  File f = SD_MMC.open(path, FILE_WRITE);
  if (f) { f.write(fb->buf, fb->len); f.close(); }
  esp_camera_fb_return(fb);

  // Append to the frame index. linked_record_id is resolved at ingest
  // against the nearest sensor timestamp — see tools/validate_ingest.py
  File idx = SD_MMC.open("/buffer/image_index.csv", FILE_APPEND);
  if (idx) {
    if (idx.size() == 0) idx.println("image_id,filename,timestamp,linked_record_id,days_after_sowing");
    idx.printf("%s,%s,%04d-%02d-%02dT%02d:%02d:00+02:00,,\n", id, strrchr(path, '/') + 1,
               t.tm_year + 1900, t.tm_mon + 1, t.tm_mday, t.tm_hour, t.tm_min);
    idx.close();
  }
}

void setup() {
  Serial.begin(115200);
  camera_config_t cfg = {};          // AI-Thinker ESP32-CAM pinout
  cfg.pixel_format = PIXFORMAT_JPEG;
  cfg.frame_size   = FRAMESIZE_SVGA; // 800x600 — adequate for stage classification
  cfg.jpeg_quality = 10;
  cfg.fb_count     = 1;
  esp_camera_init(&cfg);

  SD_MMC.begin();
  SD_MMC.mkdir("/raw/images");
  SD_MMC.mkdir("/buffer");

  WiFi.begin(WIFI_SSID, WIFI_PASS);
  configTime(TZ_OFFSET_S, 0, "pool.ntp.org");
}

void loop() {
  captureFrame();
  esp_sleep_enable_timer_wakeup(3600ULL * 1000000ULL);   // hourly
  esp_deep_sleep_start();
}
