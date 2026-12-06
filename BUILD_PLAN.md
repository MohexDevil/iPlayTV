# iPlayTV — Build 1

Status: planned; no APK built yet.

Target: Android TV and TV boxes, including GTEL RED GT11 (reported Android 14). ARM32 and ARM64.

Use an audited, license-compatible Chiaki Android TV upstream; preserve license and attribution. Establish a reproducible baseline APK before modifying rendering.

Requirements: PS5 local and PSN remote connectivity, no mandatory VPN or manual port forwarding; DualSense USB/Bluetooth; hardware H.264/H.265 decoding; 1080p60 source; adaptive/manual bitrate; TV D-pad navigation; Portuguese UI.

Graphics: optional spatial upscaling to 4K, experimental motion interpolation from 60 to 120 fps, capability detection, safe fallback and explicit experimental override. Distinguish decoded, generated, presented FPS and output refresh rate. Never label frame duplication as interpolation. Do not promise native 4K/120 streaming. Benchmark latency and dropped frames.

CI: build signed test APKs for ARM32/ARM64, publish artifacts only after successful build; document tests and limitations. Never embed PSN credentials or signing secrets.
