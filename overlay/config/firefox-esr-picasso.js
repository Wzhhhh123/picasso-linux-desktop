// Picasso boot223. Keep Firefox's canvas work off the experimental MSM queue.
// These are defaults, so the user can override them in Firefox.
pref("gfx.webrender.software", true);
pref("layers.acceleration.disabled", true);
pref("gfx.canvas.accelerated", false);
pref("media.hardware-video-decoding.enabled", false);
