/* Track each GBM front-buffer loan across the real RetroArch swap and
 * teardown functions. No physical display or special devices are needed. */
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <string.h>

#define HAVE_EGL
#define EGL_NO_SURFACE NULL
#define GBM_FORMAT_XRGB8888 0
#define GBM_BO_USE_SCANOUT 1
#define GBM_BO_USE_RENDERING 2
#define DRM_MODE_PAGE_FLIP_EVENT 1
#define RARCH_DBG(...) ((void)0)
#define RARCH_LOG(...) ((void)0)
#define RARCH_ERR(...) ((void)0)

struct gbm_surface { bool active; };
struct gbm_bo { bool locked; };
struct drm_fb { unsigned fb_id; };
typedef struct { void *dpy, *surf; } egl_ctx_data_t;
typedef void *EGLNativeWindowType;
typedef struct { struct { unsigned video_max_swapchain_images; } uints; } settings_t;
typedef struct {
   int fd, interval, fb_width, fb_height;
   bool waiting_for_flip;
   struct gbm_surface *gbm_surface;
   void *gbm_dev;
   struct gbm_bo *bo, *next_bo;
   egl_ctx_data_t egl;
} gfx_ctx_drm_data_t;

static struct gbm_surface surface;
static struct gbm_bo pool[3];
static struct drm_fb fb = { 3 };
static settings_t settings = {{3}};
static bool switch_mode, *pending;
static int g_drm_fd, g_crtc_id, g_connector_id;
static void *g_drm_mode;
static bool wait_error, queue_error, fb_error, lock_error, mode_error;
static bool create_error, egl_error;
static unsigned held, returned, loans, bad_teardown;

static settings_t *config_get_ptr(void) { return &settings; }
static struct gbm_bo *gbm_surface_lock_front_buffer(struct gbm_surface *s)
{
   assert(s == &surface && s->active);
   if (lock_error) return NULL;
   for (size_t i = 0; i < 3; i++)
      if (!pool[i].locked)
      {
         pool[i].locked = true;
         held++;
         loans++;
         return &pool[i];
      }
   assert(false);
   return NULL;
}
static void gbm_surface_release_buffer(struct gbm_surface *s, struct gbm_bo *bo)
{
   assert(s == &surface && s->active && bo && bo->locked && held);
   bo->locked = false;
   held--;
   returned++;
}
static void *gbm_bo_get_user_data(struct gbm_bo *bo)
{
   assert(bo && bo->locked);
   return NULL;
}
static struct drm_fb *drm_fb_get_from_bo(struct gbm_bo *bo)
{
   assert(bo && bo->locked);
   return fb_error ? NULL : &fb;
}
static int drmModeSetCrtc(int fd, int id, unsigned buffer, int x, int y,
                          int *connector, int count, void *mode)
{
   assert(fd == 7 && id == 2 && buffer == fb.fb_id && !x && !y);
   assert(connector && count == 1 && mode);
   return mode_error ? -1 : 0;
}
static int drmModePageFlip(int fd, int id, unsigned buffer, int flags, bool *waiting)
{
   assert(fd == 7 && id == 2 && buffer == fb.fb_id && flags == 1);
   assert(waiting && !pending);
   if (queue_error) return -1;
   pending = waiting;
   return 0;
}
static bool drm_wait_flip(int timeout)
{
   assert(pending && *pending);
   if (wait_error || !timeout) return false;
   *pending = false;
   pending = NULL;
   return true;
}
static void drm_restore_crtc(void) { pending = NULL; }
static void drm_free(void) {}
static void drmDropMaster(int fd) { assert(fd == 7); }
static void fake_close(int fd) { assert(fd == 7); }
#define close fake_close
static void gbm_device_destroy(void *dev) { assert(dev && !surface.active); }
static struct gbm_surface *gbm_surface_create(void *dev, int w, int h,
                                               int format, int usage)
{
   assert(!surface.active && dev && w && h && !format && usage == 3);
   if (create_error) return NULL;
   surface.active = true;
   return &surface;
}
static void gbm_surface_destroy(struct gbm_surface *s)
{
   assert(s == &surface && s->active);
   if (held) bad_teardown++;
   s->active = false;
}
static bool gbm_surface_has_free_buffers(struct gbm_surface *s)
{
   assert(s && s->active);
   return held < 3;
}
static bool egl_create_surface(egl_ctx_data_t *e, void *s)
{
   assert(s == &surface && surface.active);
   e->surf = egl_error ? NULL : s;
   return e->surf != NULL;
}
static void egl_bind_hw_render(egl_ctx_data_t *e, bool on) { assert(on && e->surf); }
static void egl_swap_buffers(egl_ctx_data_t *e) { assert(e->surf && surface.active); }
static void eglDestroySurface(void *dpy, void *s)
{
   assert(dpy && s == &surface && surface.active);
   if (held) bad_teardown++;
}
static void egl_destroy(egl_ctx_data_t *e)
{
   if (e->surf) eglDestroySurface(e->dpy, e->surf);
   e->surf = NULL;
}

/* Built directly from the pinned source before and after the SQ patch. */
#include "sq_scanout.inc"

static void start(gfx_ctx_drm_data_t *d)
{
   assert(!held && !pending && !surface.active && !switch_mode);
   memset(d, 0, sizeof(*d));
   d->fd = g_drm_fd = 7;
   d->interval = 1;
   d->fb_width = 1280;
   d->fb_height = 720;
   g_drm_mode = d;
   g_crtc_id = 2;
   d->gbm_dev = d;
   d->egl.dpy = d;
   d->gbm_surface = gbm_surface_create(d, 1280, 720, 0, 3);
   assert(egl_create_surface(&d->egl, d->gbm_surface));
   d->bo = gbm_surface_lock_front_buffer(d->gbm_surface);
}
static void finish(gfx_ctx_drm_data_t *d)
{
   gfx_ctx_drm_destroy_resources(d);
   assert(!bad_teardown && !held && returned == loans && !pending);
   assert(!d->bo && !d->next_bo && !d->gbm_surface && !d->waiting_for_flip);
}
int main(void)
{
   gfx_ctx_drm_data_t d;
   start(&d);
   gfx_ctx_drm_swap_buffers(&d);
   gfx_ctx_drm_destroy_resources(&d);
   /* The SQ 11 driver drops its last buffer without returning it. */
   if (held == 1 && bad_teardown && returned + 1 == loans) return 44;
   assert(!bad_teardown && !held && returned == loans);
   for (int i = 0; i < 100; i++)
   {
      start(&d);
      settings.uints.video_max_swapchain_images = 2 + (i & 1);
      for (int j = 0; j < 10; j++) gfx_ctx_drm_swap_buffers(&d);
      assert(held == 1 + (i & 1u));
      finish(&d);
   }
   start(&d);
   gfx_ctx_drm_swap_buffers(&d);
   wait_error = true;
   finish(&d);
   wait_error = false;
   start(&d);
   d.next_bo = d.bo; /* Same pointer after a completed flip on older paths. */
   finish(&d);
   bool *errors[] = {&lock_error, &fb_error, &queue_error};
   for (size_t i = 0; i < 3; i++)
   {
      start(&d);
      *errors[i] = true;
      gfx_ctx_drm_swap_buffers(&d);
      assert(held == 1 && !pending && !d.next_bo);
      *errors[i] = false;
      gfx_ctx_drm_swap_buffers(&d);
      finish(&d);
   }
   bool *mode_errors[] = {&mode_error, &create_error, &egl_error};
   for (size_t i = 0; i < 3; i++)
   {
      start(&d);
      gfx_ctx_drm_swap_buffers(&d);
      switch_mode = true;
      wait_error = true;
      gfx_ctx_drm_swap_buffers(&d);
      assert(held == 2 && pending);
      wait_error = false;
      *mode_errors[i] = true;
      gfx_ctx_drm_swap_buffers(&d);
      assert(!held && !pending);
      *mode_errors[i] = false;
      gfx_ctx_drm_swap_buffers(&d);
      assert(held == 1 && !pending && d.bo && !d.next_bo && !switch_mode);
      finish(&d);
   }
   return 0;
}
