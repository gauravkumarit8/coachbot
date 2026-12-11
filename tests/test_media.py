"""Offline tests: pictures served from the site for social posts. Run: python -m tests.test_media"""
import logging, os, struct, tempfile
from pathlib import Path

from tests import fastapi_stub
fastapi_stub.install()
os.environ.update(COACHBOT_DB=os.path.join(tempfile.mkdtemp(), "t.db"), LLM_PROVIDER="anthropic", COACHBOT_BACKGROUND_JOBS="0")

from app import main  # noqa: E402
from fastapi import HTTPException  # noqa: E402

logging.disable(logging.CRITICAL)
REPO = Path(__file__).resolve().parent.parent
real_dir = main.MEDIA_DIR

# ---- what is served, and what is refused ----
root = Path(tempfile.mkdtemp()); media_dir = root / "media"; media_dir.mkdir()
for n in ("a.png", "b.JPG", "c.mp4", "d.webp", "e.jpeg", "notes.txt", ".hidden.png", "x.html"):
    (media_dir / n).write_bytes(b"data")
(media_dir / "sub").mkdir(); (media_dir / "sub" / "f.png").write_bytes(b"data")
(root / "secret.png").write_bytes(b"secret")
if hasattr(os, "symlink"):
    try:
        os.symlink(root / "secret.png", media_dir / "link.png")
    except OSError:
        pass
main.MEDIA_DIR = media_dir
for ok in ("a.png", "b.JPG", "c.mp4", "d.webp", "e.jpeg"):
    assert main.media_path(ok) == (media_dir / ok).resolve(), ok
for bad in ("", None, "notes.txt", "x.html", ".hidden.png", "nope.png", "sub", "sub/f.png", "../secret.png", "..\\secret.png", "a/../a.png", "%2e%2e/secret.png",
            "a.png ", "a.png.txt", "a", "a.PNGX", "x" * 120 + ".png", "a.png\x00.txt", "link.png", "/etc/passwd", "C:\\x.png"):
    assert main.media_path(bad) is None, repr(bad)

def code_of(fn, *a):
    try:
        fn(*a)
    except HTTPException as e:
        return e.status_code
    return 200
r = main.media("a.png")
assert r.media_type == "image/png" and r.headers["Cache-Control"].startswith("public") and Path(r.path).name == "a.png"
assert main.media("b.JPG").media_type == "image/jpeg" and main.media("c.mp4").media_type == "video/mp4" and main.media("d.webp").media_type == "image/webp"
assert code_of(main.media, "../secret.png") == 404 and code_of(main.media, "notes.txt") == 404 and code_of(main.media, "nope.png") == 404
assert main.app.routes[("GET", "/media/{name}")] is main.app.routes[("HEAD", "/media/{name}")] is main.media
assert "/media/" not in main.robots().body                                                  # never block the scheduler's and Instagram's fetchers
main.MEDIA_DIR = real_dir

# ---- the pictures that ship with the site are real, correctly sized Instagram slides ----
def png_size(path):
    b = Path(path).read_bytes(); assert b[:8] == b"\x89PNG\r\n\x1a\n", path
    return struct.unpack(">II", b[16:24])
for post, count in (("post1", 7), ("post2", 5), ("post4", 5)):
    for i in range(1, count + 1):
        f = REPO / "media" / f"{post}-slide{i}.png"
        assert f.is_file() and png_size(f) == (1080, 1350) and f.stat().st_size < 600_000, f   # 4:5 portrait, small enough to load fast
        assert main.media_path(f"{post}-slide{i}.png") == f.resolve()
import shutil, subprocess
for reel_name in ("post3-reel.mp4", "post3-reel-v2.mp4"):                                 # Reels: MP4s that Instagram accepts
    reel = REPO / "media" / reel_name
    assert reel.is_file() and reel.read_bytes()[4:8] == b"ftyp" and 100_000 < reel.stat().st_size < 20_000_000
    assert main.media(reel_name).media_type == "video/mp4"
    if shutil.which("ffprobe"):
        out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_name,width,height,pix_fmt:format=duration", "-of", "default=nw=1", str(reel)],
                             capture_output=True, text=True).stdout
        assert "codec_name=h264" in out and "width=1080" in out and "height=1920" in out and "pix_fmt=yuv420p" in out, out
        assert 3 <= float(out.split("duration=")[1].split()[0]) <= 90, out                # Reels are 3 to 90 seconds
print("media tests passed")
