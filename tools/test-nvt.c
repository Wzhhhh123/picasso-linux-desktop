// SPDX-License-Identifier: GPL-2.0-only
// Mock only the input API. decoder.h is assembled from the built driver.
#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
enum { MT_TOOL_FINGER, ABS_MT_POSITION_X, ABS_MT_POSITION_Y, BTN_TOUCH };
#define BIT(x) (1u << (x))
struct input_dev {
	int slot, events, syncs, frames;
	u32 active, in_frame;
	u16 x[10], y[10];
	bool touching;
};
struct nvt_ts {
	struct input_dev *input;
	u32 slots, contacts, report_count;
	u16 last_x[10], last_y[10];
	unsigned int abs_x_max, abs_y_max;
};
static void input_mt_slot(struct input_dev *d, int s)
{
	assert(s >= 0 && s < 10 && !(d->in_frame & BIT(s)));
	d->slot = s;
}
static void input_mt_report_slot_state(struct input_dev *d, int tool, bool active)
{
	assert(tool == MT_TOOL_FINGER && active);
	d->in_frame |= BIT(d->slot);
	d->events++;
}
static void input_report_abs(struct input_dev *d, int key, u16 value)
{
	assert(d->in_frame & BIT(d->slot));
	assert(key == ABS_MT_POSITION_X || key == ABS_MT_POSITION_Y);
	(key == ABS_MT_POSITION_X ? d->x : d->y)[d->slot] = value;
}
static void input_mt_sync_frame(struct input_dev *d)
{
	d->active = d->in_frame;
	d->in_frame = 0;
	d->frames++;
}
static void input_report_key(struct input_dev *d, int key, bool pressed)
{
	assert(key == BTN_TOUCH && pressed == !!d->active);
	d->touching = pressed;
}
static void input_sync(struct input_dev *d)
{
	d->syncs++;
}
#include <decoder.h>
_Static_assert(NVT_MAX_FINGERS == 10 && NVT_POINT_DATA_LEN == 60, "Unexpected report format");
_Static_assert(NVT_WRITE_CHUNK == 64, "Preserve the validated firmware write size");

static void record(u8 *point, unsigned int i, unsigned int slot, unsigned int state, u16 x, u16 y)
{
	assert(i < 10 && slot <= 31 && state < 8 && x < 4096 && y < 4096);
	u8 *rec = point + 6*i;
	rec[0] = (u8)((slot << 3) | state);
	rec[1] = (u8)(x >> 4);
	rec[2] = (u8)(y >> 4);
	rec[3] = (u8)((x << 4) | (y & 15));
	rec[4] = 9;
	rec[5] = 1;
}
static void check(struct nvt_ts *ts, const u8 *point, u32 expected, int changed)
{
	struct input_dev *d = ts->input;
	int before = d->syncs;
	int contacts = d->events;
	nvt_report_touch(ts, point);
	assert(d->syncs == before+changed && d->syncs == d->frames);
	assert((u32)d->syncs == ts->report_count && ts->slots == expected);
	assert(expected == d->active && d->touching == !!expected && !d->in_frame);
	assert(d->events == contacts+changed*__builtin_popcount(expected));
	assert((u32)d->events == ts->contacts);
}
int main(void)
{
	long page = sysconf(_SC_PAGESIZE);
	assert(page > 1024);
	u8 *mem = mmap(NULL, 2*page, PROT_READ|PROT_WRITE, MAP_PRIVATE|MAP_ANONYMOUS, -1, 0);
	assert(mem != MAP_FAILED && !mprotect(mem+page, page, PROT_NONE));
	// The first byte beyond the new 60-byte report is inaccessible.
	u8 *point = mem + page - NVT_POINT_DATA_LEN;
	struct input_dev d = {0};
	struct nvt_ts t = { .input=&d, .abs_x_max=1080, .abs_y_max=2400 };
	memset(point, 0xff, 60);
	check(&t, point, 0, 0);
	record(point, 0, 1, 1, 0, 0);
	record(point, 9, 10, 1, 1079, 2399);
	check(&t, point, BIT(0)|BIT(9), 1);
	assert(!d.x[0] && !d.y[0] && d.x[9] == 1079 && d.y[9] == 2399);
	record(point, 9, 10, 2, 1079, 2399);
	check(&t, point, BIT(0)|BIT(9), 0);
	record(point, 9, 10, 2, 1061, 2301);
	check(&t, point, BIT(0)|BIT(9), 1);
	assert(d.x[9] == 1061 && d.y[9] == 2301);
	record(point, 0, 1, 3, 0, 0);
	check(&t, point, BIT(9), 1);
	memset(point, 0xff, 60);
	check(&t, point, 0, 1);
	for (unsigned int n=1; n<=10; n++) {
		for (unsigned int step=0; step<1024; step++) {
			memset(point, 0xff, 60);
			for (unsigned int s=0; s<n; s++)
				record(point, (step+s)%10, s+1, step ? 2 : 1,
				       (s*23+step)%1080, (s*251+step*2)%2400);
			check(&t, point, BIT(n)-1, 1);
			for (unsigned int s=0; s<n; s++) {
				assert(d.x[s] == (s*23+step)%1080);
				assert(d.y[s] == (s*251+step*2)%2400);
			}
			check(&t, point, BIT(n)-1, 0);
		}
		memset(point, 0xff, 60);
		check(&t, point, 0, 1);
	}
	for (unsigned int s=0; s<32; s++)
		for (unsigned int state=0; state<8; state++) {
			u32 valid = s>0 && s<=10 && (state==1 || state==2) ? BIT(s-1) : 0;
			record(point, 9, s, state, 313, 173);
			check(&t, point, valid, !!valid);
			record(point, 9, s, state, 1080, 200);
			check(&t, point, 0, !!valid);
			record(point, 9, s, state, 0, 2400);
			check(&t, point, 0, 0);
		}
	assert(!munmap(mem, 2*page));
	printf("PASS: 1..10 contacts, 10240 moving frames, 10240 repeats, 256 slot/status combinations, full release, %d syncs\n", d.syncs);
	return 0;
}
