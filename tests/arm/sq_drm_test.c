/* Minimal libdrm test double. The functions under test come from the exact
 * release tarball. Exercise cold and active routes without opening a device. */
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <poll.h>

#define DRM_MODE_CONNECTED 1
#define DRM_MODE_CONNECTOR_HDMIA 11
#define MAX(a,b) ((a) > (b) ? (a) : (b))
#define RARCH_LOG(...) ((void)0)
#define RARCH_WARN(...) ((void)0)
typedef int drmEventContext;
typedef struct { unsigned clock, htotal, vtotal; } drmModeModeInfo;
typedef struct {
   uint32_t connector_id, encoder_id, connector_type;
   int connection, count_modes, count_encoders;
   uint32_t *encoders;
   drmModeModeInfo *modes;
} drmModeConnector, *drmModeConnectorPtr;
typedef struct { uint32_t crtc_id, buffer_id, x, y; drmModeModeInfo mode; } drmModeCrtc;
typedef struct { uint32_t encoder_id, crtc_id, possible_crtcs; } drmModeEncoder;
typedef struct {
   int count_connectors, count_encoders, count_crtcs;
   uint32_t *connectors, *encoders, *crtcs;
} drmModeRes;

static uint32_t outputs[] = {27, 33}, encoders[] = {10, 11}, crtc_ids[] = {77, 78};
static drmModeModeInfo modes[3] = {{74250, 1650, 750}};
static drmModeRes resources = {1, 2, 1, outputs, encoders, crtc_ids};
static drmModeConnector connector = {
   27, 0, DRM_MODE_CONNECTOR_HDMIA, DRM_MODE_CONNECTED, 3, 1, &encoders[1], modes
};
static drmModeEncoder advertised = {11, 0, 1}, unrelated = {10, 0, 1};
static drmModeCrtc crtc;
static int outstanding, unavailable;
static int connector_refs, reads, waits, settle_at, lost_at, changed_at;
static int fake_wait(struct pollfd *fds, nfds_t nfds, int ms)
{
   assert(!fds && !nfds && ms == 100 && !connector_refs);
   assert(++waits <= 10);
   return 0;
}
#define poll fake_wait
static drmModeRes *drmModeGetResources(int fd) { (void)fd; return &resources; }
static drmModeConnector *drmModeGetConnector(int fd, uint32_t id)
{
   (void)fd;
   if (id != connector.connector_id) return NULL;
   ++reads;
   if (reads == lost_at) return NULL;
   if (reads == settle_at)
   {
      connector.connection = DRM_MODE_CONNECTED;
      connector.count_modes = 3;
      connector.modes = modes;
   }
   if (reads == changed_at) connector.connector_type = 0;
   assert(!connector_refs);
   ++connector_refs;
   return &connector;
}
static drmModeEncoder *drmModeGetEncoder(int fd, uint32_t id)
{
   (void)fd;
   if (unavailable && id == 11) return NULL;
   ++outstanding;
   return id == 11 ? &advertised : &unrelated;
}
static drmModeCrtc *drmModeGetCrtc(int fd, uint32_t id)
{
   (void)fd;
   crtc.crtc_id = id;
   return &crtc;
}
static void drmModeFreeEncoder(drmModeEncoder *enc) { (void)enc; --outstanding; }
static void drmModeFreeConnector(drmModeConnector *conn)
{
   assert(conn == &connector && connector_refs == 1);
   --connector_refs;
}
#define drmModeFreeCrtc(x) ((void)(x))
#define drmModeFreeResources(x) ((void)(x))
#define drmModeSetCrtc(...) ((void)0)
/* The upstream refresh-rate callback ignores its required user parameter. */
#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wunused-parameter"
#include "gfx/common/drm_common.c"
#pragma GCC diagnostic pop

static bool probe_monitor(unsigned monitor)
{
   bool found;
   waits = reads = 0;
   assert(drm_get_resources(4));
   found = drm_get_connector(4, monitor) && drm_get_encoder(4);
   if (found)
   {
      drm_setup(4);
      assert(g_crtc_id == 77 && g_connector_id == 27);
      assert(g_drm_encoder->encoder_id == 11);
      assert(g_orig_crtc && g_orig_crtc->crtc_id == 77);
      drm_restore_crtc();
   }
   drm_free();
   assert(!outstanding && !connector_refs);
   return found;
}

static bool probe(void)
{
   return probe_monitor(0);
}

int main(void)
{
   (void)fake_wait;
   if (!probe()) return 42; /* Original SQ 01 failure. */
   assert(!waits);
   advertised.crtc_id = 0;
   connector.encoder_id = 11;
   assert(probe()); /* Known encoder with no CRTC yet. */
   resources.count_crtcs = 2;
   assert(probe()); /* Existing assignment always wins. */
   connector.encoder_id = advertised.crtc_id = 0;
   assert(!probe()); /* Ambiguous controller. */
   resources.count_crtcs = 1;
   resources.count_connectors = 2;
   assert(!probe());
   resources.count_connectors = 1;
   advertised.possible_crtcs = 2;
   assert(!probe()); /* Unsupported controller, never take the unrelated encoder. */
   advertised.possible_crtcs = 1;
   connector.count_encoders = 0;
   assert(!probe());
   connector.count_encoders = 1;
   unavailable = 1;
   assert(!probe());
   unavailable = 0;
   advertised.crtc_id = 78;
   assert(!probe());
   advertised.crtc_id = 0;
   connector.connector_type = 0;
   assert(!probe());
   connector.connector_type = DRM_MODE_CONNECTOR_HDMIA;
   connector.count_modes = 0;
   assert(!probe());
   connector.count_modes = 3;
   connector.connection = 0;
   assert(!probe());
   connector.connection = DRM_MODE_CONNECTED;
   assert(probe());

   /* A successful enumeration is insufficient. Re-query the actual output
    * after three empty reads and release each rejected snapshot. */
   connector.connection = 0;
   connector.count_modes = 0;
   settle_at = 4;
   if (!probe()) return 43; /* SQ 09 returned to a blank display. */
   assert(waits == 2 && reads == 4);
   connector.count_modes = 0;
   lost_at = 3;
   settle_at = 12;
   assert(probe_monitor(1) && waits == 10 && reads == 12);
   lost_at = settle_at = 0;
   connector.modes = NULL;
   assert(!probe() && waits == 10);
   connector.modes = modes;
   connector.connection = 0;
   assert(!probe() && waits == 10 && reads == 12);
   assert(!probe_monitor(2) && !waits);
   resources.count_connectors = 2;
   assert(!probe() && !waits);
   resources.count_connectors = 1;
   resources.count_crtcs = 2;
   assert(!probe() && !waits);
   resources.count_crtcs = 1;
   changed_at = settle_at = 3;
   assert(!probe() && waits == 1); /* Stop on a different connector type. */
   changed_at = settle_at = 0;
   connector.connection = 0;
   assert(!probe() && !waits);
   connector.connector_type = DRM_MODE_CONNECTOR_HDMIA;
   connector.connection = DRM_MODE_CONNECTED;
   assert(probe() && !waits && reads == 2);
   return 0;
}
