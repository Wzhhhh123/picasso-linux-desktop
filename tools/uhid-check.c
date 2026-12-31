// SPDX-License-Identifier: GPL-3.0-or-later
// Regression test exclusively for the diskless, networkless test-r1.sh VM.
// No Bluetooth radio, controller, pairing or physical input path is exercised.
#define _GNU_SOURCE
#include <limits.h>
#include <linux/netlink.h>
#include <sys/socket.h>
#include <fcntl.h>
#include <glob.h>
#include <linux/input.h>
#include <linux/uhid.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static void fail(const char *expr, int line)
{
    fprintf(stderr, "UHID self-test failed at line %d: %s\n", line, expr);
    exit(1);
}
#define CHECK(x) do { if (!(x)) fail(#x, __LINE__); } while (0)

static int readstr(const char *path, char *s, size_t size)
{
    FILE *f = fopen(path, "r");
    if (!f)
        return 0;
    int ok = fgets(s, size, f) != NULL;
    fclose(f);
    if (ok)
        s[strcspn(s, "\n")] = '\0';
    return ok;
}

static void vm_only(void)
{
    char buf[1024];
    CHECK(getuid() == 0);
    CHECK(readstr("/sys/firmware/devicetree/base/model", buf, sizeof buf));
    CHECK(strcmp(buf, "linux,dummy-virt") == 0);
    CHECK(readstr("/proc/cmdline", buf, sizeof buf));
    CHECK(strstr(buf, "rdinit=/selftest") && strstr(buf, "console=ttyAMA0"));
    CHECK(access("/dev/sda", F_OK) && access("/dev/vda", F_OK));
    CHECK(access("/dev/dri", F_OK) && access("/etc/picasso-root", F_OK));
}

// A relative pointer, plus a one-bit, non-text F13 test key.
static const unsigned char mouse[] = {
    5,1, 9,2, 0xa1,1, 9,1, 0xa1,0,
    5,9, 0x19,1, 0x29,3, 0x15,0, 0x25,1, 0x95,3, 0x75,1, 0x81,2,
    0x95,1, 0x75,5, 0x81,1, 5,1, 9,0x30, 9,0x31,
    0x15,0x81, 0x25,0x7f, 0x75,8, 0x95,2, 0x81,6, 0xc0,0xc0
};
static const unsigned char keyboard[] = {
    5,1, 9,6, 0xa1,1, 5,7, 9,0x68, 0x15,0, 0x25,1, 0x75,1, 0x95,1,
    0x81,2, 0x75,7, 0x95,1, 0x81,1, 0xc0
};
struct testdev {
    const char *name;
    const unsigned char *desc;
    size_t len;
    int handle;
    int input;
};

static int find_node(const char *name, char *node, size_t max)
{
    glob_t g = {0};
    int rc = glob("/sys/class/input/event*/device/name", 0, NULL, &g);
    CHECK(rc == 0 || rc == GLOB_NOMATCH);
    int found = 0;
    for (size_t i = 0; i < g.gl_pathc; ++i) {
        char s[128];
        if (!readstr(g.gl_pathv[i], s, sizeof s) || strcmp(s, name))
            continue;
        unsigned int number;
        CHECK(sscanf(g.gl_pathv[i], "/sys/class/input/event%u/device/name", &number) == 1);
        int n = snprintf(node, max, "/dev/input/event%u", number);
        CHECK(n > 0 && (size_t)n < max);
        found++;
    }
    globfree(&g);
    CHECK(found <= 1);
    return found;
}

static void send_event(struct testdev *d, struct uhid_event *event)
{
    CHECK(write(d->handle, event, sizeof *event) == (ssize_t)sizeof *event);
}

static void wait_type(struct testdev *d, unsigned int type)
{
    struct pollfd p = { .fd = d->handle, .events = POLLIN };
    for (int i = 0; i < 8; i++) {
        struct uhid_event e = {0};
        CHECK(poll(&p, 1, 3000) == 1 && (p.revents & POLLIN));
        CHECK(read(d->handle, &e, sizeof e) >= (ssize_t)sizeof e.type);
        if (e.type == type)
            return;
    }
    fail("missing UHID notification", __LINE__);
}

// An evdev node and UHID_OPEN can both appear during hid_device_probe().
// Until that probe returns, the HID input lock may still reject a report.
// Subscribe before creating the device and wait for *its* kernel bind event
// instead of delaying a fixed interval or replaying lost test reports.
static int subscribe_bind(void)
{
    int fd = socket(AF_NETLINK, SOCK_DGRAM | SOCK_CLOEXEC | SOCK_NONBLOCK,
                    NETLINK_KOBJECT_UEVENT);
    CHECK(fd >= 0);
    struct sockaddr_nl addr = { .nl_family = AF_NETLINK, .nl_groups = 1 };
    CHECK(bind(fd, (struct sockaddr *)&addr, sizeof addr) == 0);
    return fd;
}

static void bound(int fd, const char *node)
{
    char path[PATH_MAX], resolved[PATH_MAX], match[PATH_MAX + 8];
    const char *event = strrchr(node, '/');
    CHECK(event != NULL);
    int n = snprintf(path, sizeof path, "/sys/class/input%s/device/device", event);
    CHECK(n > 0 && (size_t)n < sizeof path);
    CHECK(realpath(path, resolved) != NULL);
    const char *prefix = "/sys/devices/virtual/misc/uhid/";
    CHECK(strncmp(resolved, prefix, strlen(prefix)) == 0);
    n = snprintf(match, sizeof match, "bind@%s", resolved + 4);
    CHECK(n > 0 && (size_t)n < sizeof match);
    struct pollfd p = { .fd = fd, .events = POLLIN };
    for (int i = 0; i < 128; i++) {
        char msg[8192];
        struct sockaddr_nl sender = {0};
        socklen_t size = sizeof sender;
        CHECK(poll(&p, 1, 3000) == 1 && (p.revents & POLLIN));
        ssize_t got = recvfrom(fd, msg, sizeof msg, 0, (struct sockaddr *)&sender, &size);
        CHECK(got > 0 && size == sizeof sender);
        if (sender.nl_pid == 0 && got > n && !memcmp(msg, match, (size_t)n + 1)) {
            close(fd);
            return;
        }
    }
    fail("no matching driver bind", __LINE__);
}

static void create(struct testdev *d)
{
    char node[80];
    CHECK(!find_node(d->name, node, sizeof node));
    int events = subscribe_bind();
    d->handle = open("/dev/uhid", O_RDWR | O_NONBLOCK | O_CLOEXEC);
    CHECK(d->handle >= 0);
    struct uhid_event e = { .type = UHID_CREATE2 };
    struct uhid_create2_req *req = &e.u.create2;
    CHECK(d->len <= sizeof req->rd_data && strlen(d->name) < sizeof req->name);
    memcpy(req->name, d->name, strlen(d->name) + 1);
    req->bus = BUS_BLUETOOTH;
    req->vendor = 0xfafe;
    req->product = d->desc == mouse ? 0x11 : 0x12;
    req->version = 1;
    req->rd_size = d->len;
    memcpy(req->rd_data, d->desc, d->len);
    send_event(d, &e);
    wait_type(d, UHID_START);
    d->input = -1;
    for (int i = 0; i < 100 && d->input < 0; ++i) {
        if (find_node(d->name, node, sizeof node))
            d->input = open(node, O_RDONLY | O_NONBLOCK | O_CLOEXEC);
        if (d->input < 0)
            usleep(20000);
    }
    CHECK(d->input >= 0);
    struct input_id id = {0};
    CHECK(ioctl(d->input, EVIOCGID, &id) == 0);
    CHECK(id.bustype == BUS_BLUETOOTH && id.vendor == req->vendor && id.product == req->product);
    wait_type(d, UHID_OPEN);
    bound(events, node);
}

static void check_report(struct testdev *d, int down)
{
    struct uhid_event report = { .type = UHID_INPUT2 };
    const int pointer = d->desc == mouse;
    report.u.input2.size = pointer ? 3 : 1;
    if (pointer)
        report.u.input2.data[1] = (unsigned char)(down ? 1 : -1);
    else
        report.u.input2.data[0] = down;
    send_event(d, &report);
    const int type = pointer ? EV_REL : EV_KEY;
    const int code = pointer ? REL_X : KEY_F13;
    const int value = pointer ? (down ? 1 : -1) : down;
    struct pollfd p = { .fd = d->input, .events = POLLIN };
    int seen = 0;
    for (int i = 0; i < 16; i++) {
        struct input_event ev;
        CHECK(poll(&p, 1, 2000) == 1 && (p.revents & POLLIN));
        CHECK(read(d->input, &ev, sizeof ev) == (ssize_t)sizeof ev);
        if (ev.type == type && ev.code == code && ev.value == value)
            seen++;
        if (ev.type == EV_SYN && ev.code == SYN_REPORT) {
            CHECK(seen == 1);
            return;
        }
    }
    fail("missing input frame", __LINE__);
}

static void remove_device(struct testdev *d)
{
    char node[80];
    close(d->input);
    struct uhid_event e = { .type = UHID_DESTROY };
    send_event(d, &e);
    close(d->handle);
    for (int i = 0; i < 50 && find_node(d->name, node, sizeof node); i++)
        usleep(10000);
    CHECK(!find_node(d->name, node, sizeof node));
}

int main(void)
{
    vm_only();
    struct testdev a = { .name = "Picasso VM mouse", .desc = mouse, .len = sizeof mouse };
    struct testdev b = { .name = "Picasso VM keyboard", .desc = keyboard, .len = sizeof keyboard };
    for (int cycle = 0; cycle < 32; ++cycle) {
        create(&a);
        create(&b);
        for (int n = 0; n < 8; n++) {
            check_report(&a, 1);
            check_report(&b, 1);
            check_report(&a, 0);
            check_report(&b, 0);
        }
        remove_device(&b);
        remove_device(&a);
    }
    puts("UHID OK: 32 mouse/keyboard cycles, 1024 input reports verified on evdev");
    return 0;
}
