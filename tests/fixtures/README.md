playback.mp4 is a generated moving FFmpeg test pattern, not a sign-language
recording. It exists so browser checks verify real H264/yuv420p playback without
private media or an FFmpeg installation in the browser test environment.

Recipe: testsrc2=size=160x120:rate=10:duration=2, libx264 CRF28, yuv420p,
movflags +faststart. The operator retains exact toolchain provenance privately.
