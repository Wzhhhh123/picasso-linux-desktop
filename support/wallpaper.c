/* Render the same hand-drawn landscape without launcher UI for GNOME. */
#include <string.h>
#include "paint.h"
int main(int argc,char **argv) {
    if(argc!=2)return 2;
    cairo_surface_t *surface=cairo_image_surface_create(CAIRO_FORMAT_RGB24,WIDTH,HEIGHT);
    c=cairo_create(surface);
    wallpaper();
    cairo_destroy(c);
    int status=cairo_surface_write_to_png(surface,argv[1]);
    cairo_surface_destroy(surface);
    return status!=CAIRO_STATUS_SUCCESS;
}
