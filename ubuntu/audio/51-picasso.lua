-- WirePlumber 0.4 (Ubuntu Noble). Apply only to this card, never to
-- headphones or USB devices. Keep the amp on the kernel's safe setting.
table.insert(alsa_monitor.rules, {
  matches = { { { "device.name", "equals", "alsa_card.platform-sound" } } },
  apply_properties = {
    ["api.alsa.use-ucm"] = true,
    ["api.alsa.soft-mixer"] = true,
    ["api.acp.auto-profile"] = false
  }
})
for _,source in ipairs({"output", "input"}) do
  table.insert(alsa_monitor.rules, {
    matches = { { { "node.name", "matches", "alsa_" .. source .. ".platform-sound.*" } } },
    apply_properties = {
      -- On the Q6ASM playback front end the default eight periods can
      -- stall at the first completion. Leave room for the next wakeup.
      ["api.alsa.period-size"] = 1024,
      ["api.alsa.period-num"] = 4,
      ["api.alsa.headroom"] = 1024,
      ["audio.format"] = "S16LE",
      ["audio.rate"] = 48000,
      ["audio.channels"] = source == "output" and 2 or 1,
      ["session.suspend-timeout-seconds"] = 5
    }
  })
end
