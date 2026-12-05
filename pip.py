#!/usr/bin/env python3
"""Yuki: native Android picture-in-picture (run after `npx cap add android`, before the Gradle build).

What it does
  1. AndroidManifest.xml  -> MainActivity gets android:supportsPictureInPicture="true"
  2. MainActivity.java    -> when the web page says "a video is playing" (window.YukiPip.setPip(true,w,h)),
                             pressing Home / switching app shrinks the app into a floating PiP window.
                             The page is told about it through window.yMxPipMode(true/false).
Safe by design: if something unexpected is found it prints a warning and leaves the build alone (exit 0).
"""
import glob, re, sys

def warn(m):
    print("pip.py: SKIPPED - " + m)
    sys.exit(0)

MANIFEST = "android/app/src/main/AndroidManifest.xml"
try:
    man = open(MANIFEST, encoding="utf-8").read()
except OSError:
    warn("AndroidManifest.xml not found")

# ---- 1) manifest ---------------------------------------------------------
m = re.search(r"<activity\b[^>]*android:name=\"[^\"]*MainActivity\"[^>]*>", man, re.S)
if not m:
    warn("MainActivity <activity> tag not found in manifest")
tag = m.group(0)
new = tag
if "supportsPictureInPicture" not in new:
    new = new.replace("<activity", '<activity android:supportsPictureInPicture="true"', 1)
need = ["orientation", "screenSize", "smallestScreenSize", "screenLayout"]
cc = re.search(r"android:configChanges=\"([^\"]*)\"", new)
if cc:
    have = cc.group(1).split("|")
    add = [x for x in need if x not in have]
    if add:
        new = new.replace(cc.group(0), 'android:configChanges="%s"' % "|".join(have + add))
else:
    new = new.replace("<activity", '<activity android:configChanges="%s"' % "|".join(need), 1)
man = man.replace(tag, new, 1)
open(MANIFEST, "w", encoding="utf-8").write(man)
print("pip.py: manifest patched")

# ---- 2) MainActivity.java -----------------------------------------------
files = glob.glob("android/app/src/main/java/**/MainActivity.java", recursive=True)
if not files:
    warn("MainActivity.java not found")
path = files[0]
src = open(path, encoding="utf-8").read()
if "YukiPipBridge" in src:
    print("pip.py: already patched")
    sys.exit(0)
for name in ("onUserLeaveHint", "onPostCreate", "onPictureInPictureModeChanged"):
    if name in src:
        warn("MainActivity already defines " + name + " (would clash) - tell Claude to merge by hand")
cm = re.search(r"class\s+MainActivity\s+extends\s+\w+\s*\{", src)
if not cm:
    warn("class MainActivity declaration not found")

JAVA = """
    // ===== Yuki picture-in-picture (added by pip.py) =====
    private volatile boolean yukiPipOn = false;
    private volatile int yukiPw = 16, yukiPh = 9;

    private android.util.Rational yukiRatio() {
        int w = Math.max(1, yukiPw), h = Math.max(1, yukiPh);
        double r = (double) w / h;
        if (r > 2.39) r = 2.39;
        if (r < 0.42) r = 0.42;
        return new android.util.Rational((int) Math.round(r * 1000), 1000);
    }

    private void yukiEnterPip() {
        if (android.os.Build.VERSION.SDK_INT >= 26) {
            try {
                enterPictureInPictureMode(new android.app.PictureInPictureParams.Builder().setAspectRatio(yukiRatio()).build());
            } catch (Exception e) { }
        }
    }

    public class YukiPipBridge {
        @android.webkit.JavascriptInterface
        public void setPip(boolean on, int w, int h) { yukiPipOn = on; yukiPw = w; yukiPh = h; }
        @android.webkit.JavascriptInterface
        public void enter(int w, int h) {
            yukiPw = w; yukiPh = h;
            runOnUiThread(new Runnable() { public void run() { yukiEnterPip(); } });
        }
    }

    @Override
    public void onUserLeaveHint() {
        super.onUserLeaveHint();
        if (yukiPipOn) yukiEnterPip();
    }

    @Override
    public void onPictureInPictureModeChanged(boolean inPip, android.content.res.Configuration cfg) {
        super.onPictureInPictureModeChanged(inPip, cfg);
        try {
            getBridge().getWebView().evaluateJavascript("window.yMxPipMode&&window.yMxPipMode(" + inPip + ")", null);
        } catch (Exception e) { }
    }

    @Override
    protected void onPostCreate(android.os.Bundle b) {
        super.onPostCreate(b);
        try {
            getBridge().getWebView().addJavascriptInterface(new YukiPipBridge(), "YukiPip");
        } catch (Exception e) { }
    }
    // ===== end Yuki picture-in-picture =====
"""
src = src[:cm.end()] + JAVA + src[cm.end():]
# widget.py keeps the WebView alive on pause/stop only while the Jukebox service runs.
# Extend that to "a video is playing" so the floating PiP window keeps playing.
KEEP = "if (YukiAudioService.running &&"
if KEEP in src:
    src = src.replace(KEEP, "if ((YukiAudioService.running || yukiPipOn) &&", 1)
    print("pip.py: keep-alive extended for PiP")
else:
    print("pip.py: note - widget keep-alive not found; PiP may pause the video on some phones")
open(path, "w", encoding="utf-8").write(src)
print("pip.py: " + path + " patched")
