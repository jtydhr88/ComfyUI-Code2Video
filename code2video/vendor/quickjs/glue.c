#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include "quickjs.h"

#define EXPORT(n) __attribute__((export_name(n)))
#define SLOTS 4
#define FNS 5

__attribute__((import_module("c2v"), import_name("measure")))
extern void host_measure(const char *font, int fl, const char *text, int tl, double *out);

struct tm *localtime_r(const time_t *restrict t, struct tm *restrict tm) {
  char s[32]; double m[9] = {0};
  int n = snprintf(s, sizeof(s), "%lld", (long long)*t);
  host_measure("\x01zone", 5, s, n, m);
  time_t shifted = *t + (time_t)m[0];
  gmtime_r(&shifted, tm);
  tm->tm_gmtoff = (long)m[0];
  return tm;
}

static JSRuntime *rt;
static JSContext *ctx;
static JSValue slot_v[SLOTS], fns[FNS];
static const char *slot_s[SLOTS];
static uint8_t *slot_p[SLOTS];
static size_t slot_n[SLOTS];
static char err[2048];

static void slot_clear(int i) {
  if (slot_s[i]) JS_FreeCString(ctx, slot_s[i]);
  JS_FreeValue(ctx, slot_v[i]);
  slot_v[i] = JS_UNDEFINED; slot_s[i] = NULL; slot_p[i] = NULL; slot_n[i] = 0;
}

static JSValue js_out(JSContext *c, JSValueConst self, int argc, JSValueConst *a) {
  int i; int64_t n = -1;
  if (JS_ToInt32(c, &i, a[0]) || i < 0 || i >= SLOTS) return JS_ThrowRangeError(c, "slot");
  slot_clear(i);
  if (JS_IsString(a[1])) {
    slot_s[i] = JS_ToCStringLen(c, &slot_n[i], a[1]);
    if (!slot_s[i]) return JS_EXCEPTION;
    slot_p[i] = (uint8_t *)slot_s[i];
  } else {
    slot_p[i] = JS_GetArrayBuffer(c, &slot_n[i], a[1]);
    if (!slot_p[i]) return JS_EXCEPTION;
    slot_v[i] = JS_DupValue(c, a[1]);
    if (!JS_ToInt64(c, &n, a[2]) && n >= 0 && (size_t)n < slot_n[i]) slot_n[i] = n;
  }
  return JS_UNDEFINED;
}

static JSValue js_measure(JSContext *c, JSValueConst self, int argc, JSValueConst *a) {
  size_t fl, tl; double m[9] = {0};
  const char *f = JS_ToCStringLen(c, &fl, a[0]), *t = JS_ToCStringLen(c, &tl, a[1]);
  if (f && t) host_measure(f, fl, t, tl, m);
  JS_FreeCString(c, f); JS_FreeCString(c, t);
  JSValue r = JS_NewArray(c);
  for (int i = 0; i < 9; i++) JS_SetPropertyUint32(c, r, i, JS_NewFloat64(c, m[i]));
  return r;
}

static JSValue js_gc(JSContext *c, JSValueConst self, int argc, JSValueConst *a) {
  JS_RunGC(rt);
  return JS_UNDEFINED;
}

static void put(const char *s) {
  if (s) strncat(err, s, sizeof(err) - 1 - strlen(err));
  else JS_FreeValue(ctx, JS_GetException(ctx));
}

static int fail(void) {
  JSValue e = JS_GetException(ctx);
  err[0] = 0;
  const char *s = JS_ToCString(ctx, e);
  put(s);
  JS_FreeCString(ctx, s);
  if (JS_IsError(e)) {
    JSValue st = JS_GetPropertyStr(ctx, e, "stack");
    s = JS_ToCString(ctx, st);
    put("\n"); put(s);
    JS_FreeCString(ctx, s);
    JS_FreeValue(ctx, st);
  }
  JS_FreeValue(ctx, e);
  return -1;
}

static int done(JSValue v) {
  JSContext *c; int r;
  if (JS_IsException(v)) return fail();
  JS_FreeValue(ctx, v);
  while ((r = JS_ExecutePendingJob(rt, &c)) > 0);
  return r < 0 ? fail() : 0;
}

EXPORT("alloc") void *alloc_(int n) { return malloc(n); }
EXPORT("release") void release_(void *p) { free(p); }
EXPORT("error") const char *error_(void) { return err; }
EXPORT("out_ptr") void *out_ptr(int i) { return slot_p[i]; }
EXPORT("out_len") int out_len(int i) { return slot_n[i]; }

EXPORT("start") int start_(int mem, int stack, const char *shim, int len) {
  rt = JS_NewRuntime();
  JS_SetMemoryLimit(rt, mem);
  JS_SetMaxStackSize(rt, stack);
  ctx = JS_NewContext(rt);
  for (int i = 0; i < SLOTS; i++) slot_v[i] = JS_UNDEFINED;
  JSValue f = JS_Eval(ctx, shim, len, "<runtime>", JS_EVAL_TYPE_GLOBAL);
  if (JS_IsException(f)) return fail();
  JSValue a[3] = { JS_NewCFunction(ctx, js_out, "out", 3), JS_NewCFunction(ctx, js_measure, "measure", 2),
                   JS_NewCFunction(ctx, js_gc, "gc", 0) };
  JSValue v = JS_Call(ctx, f, JS_UNDEFINED, 3, a);
  JS_FreeValue(ctx, f);
  for (int i = 0; i < 3; i++) JS_FreeValue(ctx, a[i]);
  if (JS_IsException(v)) return fail();
  for (int i = 0; i < FNS; i++) fns[i] = JS_GetPropertyUint32(ctx, v, i);
  JS_FreeValue(ctx, v);
  return 0;
}

EXPORT("eval") int eval_(const char *code, int len, int compile_only) {
  return done(JS_Eval(ctx, code, len, "<layer>", JS_EVAL_TYPE_GLOBAL | (compile_only ? JS_EVAL_FLAG_COMPILE_ONLY : 0)));
}

EXPORT("call") int call_(int i, const char *text, int len) {
  JSValue a = JS_NewStringLen(ctx, text, len);
  int r = done(JS_Call(ctx, fns[i], JS_UNDEFINED, 1, &a));
  JS_FreeValue(ctx, a);
  return r;
}
