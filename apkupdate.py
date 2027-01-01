#!/usr/bin/env python3
"""Yuki: in-app APK update (run after widget.py, before the Gradle build).

Native side only: check version.txt of the `latest` release, download the APK and
open the Android installer. The dialog and progress bar are drawn by index.html.
"""
import glob, os, re

REL = "https://github.com/tharindu2010bro-cmd/Yuki/releases/download/latest/"
MANIFEST = "android/app/src/main/AndroidManifest.xml"

mains = glob.glob("android/app/src/main/java/**/MainActivity.java", recursive=True)
if not mains:
    raise SystemExit("apkupdate.py: MainActivity.java not found")
main = mains[0]
src = open(main, encoding="utf-8").read()
pkg = re.search(r"^package\s+([\w.]+);", src, re.M).group(1)

JAVA = r'''package __PKG__;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import androidx.core.content.FileProvider;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;

public class YukiUpdate {
    private static final String BASE = "__REL__";

    private static HttpURLConnection open(String name) throws Exception {
        HttpURLConnection c = (HttpURLConnection) new URL(BASE + name).openConnection();
        c.setConnectTimeout(15000);
        c.setReadTimeout(30000);
        c.setUseCaches(false);
        if (c.getResponseCode() != 200) throw new Exception("HTTP " + c.getResponseCode());
        return c;
    }

    private static void toast(final Activity a, final String m) {
        a.runOnUiThread(() -> android.widget.Toast.makeText(a, m, 1).show());
    }

    public static long latest() throws Exception {
        try (InputStream in = open("version.txt").getInputStream()) {
            byte[] b = new byte[32];
            int n = in.read(b);
            return Long.parseLong(new String(b, 0, n, "UTF-8").trim());
        }
    }

    /** The app's own version number (for example 48.43) of the released APK, or "" if unknown. */
    public static String latestName() {
        try (java.io.BufferedReader r = new java.io.BufferedReader(
                new java.io.InputStreamReader(open("build.txt").getInputStream(), "UTF-8"))) {
            String s = String.valueOf(r.readLine()).trim();
            return s.matches("[0-9.]{1,12}") ? s : "";
        } catch (Exception e) {
            return "";
        }
    }

    public static long current(Activity a) throws Exception {
        return a.getPackageManager().getPackageInfo(a.getPackageName(), 0).versionCode;
    }

    public interface Progress {
        void at(int percent);
    }

    /** SHA-256 the release workflow published for this APK. */
    private static String expectedHash() throws Exception {
        try (java.io.BufferedReader r = new java.io.BufferedReader(
                new java.io.InputStreamReader(open("sha256.txt").getInputStream(), "UTF-8"))) {
            String h = String.valueOf(r.readLine()).trim().toLowerCase(java.util.Locale.US);
            if (!h.matches("[0-9a-f]{64}")) throw new Exception("bad checksum file");
            return h;
        }
    }

    private static final long MAX_BYTES = 200L * 1024 * 1024;

    /** Downloads the APK (call off the main thread). */
    public static File download(Activity a, Progress p) throws Exception {
        File f = new File(a.getCacheDir(), "yuki-update.apk");
        String want = expectedHash();
        MessageDigest md = MessageDigest.getInstance("SHA-256");
        HttpURLConnection c = open("app-debug.apk");
        long total = c.getContentLength(), done = 0;
        int last = -1;
        try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(f)) {
            byte[] b = new byte[65536];
            int n;
            while ((n = in.read(b)) != -1) {
                out.write(b, 0, n);
                md.update(b, 0, n);
                if (done + n > MAX_BYTES) throw new Exception("file too large");
                done += n;
                int pc = total > 0 ? (int) (done * 100 / total) : 0;
                if (pc != last) p.at(last = pc);
            }
        }
        if (total > 0 && done != total) throw new Exception("incomplete download");
        StringBuilder got = new StringBuilder();
        for (byte x : md.digest()) got.append(String.format("%02x", x & 0xff));
        if (!want.equals(got.toString())) {
            f.delete();
            throw new Exception("checksum mismatch, try again later");
        }
        return f;
    }

    public static void install(Activity a, File f) {
        Uri uri = FileProvider.getUriForFile(a, a.getPackageName() + ".fileprovider", f);
        a.startActivity(new Intent(Intent.ACTION_VIEW)
            .setDataAndType(uri, "application/vnd.android.package-archive")
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
    }
}
'''
PLUGIN = r'''package __PKG__;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

@CapacitorPlugin(name = "YukiUpdate")
public class YukiUpdatePlugin extends Plugin {
    @PluginMethod
    public void check(PluginCall call) {
        new Thread(() -> {
            try {
                long latest = YukiUpdate.latest(), mine = YukiUpdate.current(getActivity());
                JSObject r = new JSObject();
                r.put("latest", latest);
                r.put("build", YukiUpdate.latestName());
                r.put("current", mine);
                r.put("available", latest > mine);
                call.resolve(r);
            } catch (Exception e) {
                call.reject(String.valueOf(e.getMessage()));
            }
        }).start();
    }

    @PluginMethod
    public void install(PluginCall call) {
        new Thread(() -> {
            try {
                java.io.File f = YukiUpdate.download(getActivity(), pc -> {
                    JSObject o = new JSObject();
                    o.put("percent", pc);
                    notifyListeners("progress", o);
                });
                getActivity().runOnUiThread(() -> {
                    try {
                        YukiUpdate.install(getActivity(), f);
                        call.resolve();
                    } catch (Exception e) {
                        call.reject(String.valueOf(e.getMessage()));
                    }
                });
            } catch (Exception e) {
                call.reject(String.valueOf(e.getMessage()));
            }
        }).start();
    }
}
'''
with open(os.path.join(os.path.dirname(main), "YukiUpdatePlugin.java"), "w", encoding="utf-8") as f:
    f.write(PLUGIN.replace("__PKG__", pkg))

with open(os.path.join(os.path.dirname(main), "YukiUpdate.java"), "w", encoding="utf-8") as f:
    f.write(JAVA.replace("__PKG__", pkg).replace("__REL__", REL))

if "YukiUpdatePlugin.class" not in src:
    hook = "super.onCreate(savedInstanceState);"
    if hook not in src:
        raise SystemExit("apkupdate.py: onCreate not found in MainActivity")
    src = src.replace(hook, "registerPlugin(YukiUpdatePlugin.class);\n        " + hook + "", 1)
    open(main, "w", encoding="utf-8").write(src)

man = open(MANIFEST, encoding="utf-8").read()
if "REQUEST_INSTALL_PACKAGES" not in man:
    man = man.replace("<application", '<uses-permission android:name="android.permission.REQUEST_INSTALL_PACKAGES"/>\n    <application', 1)
    open(MANIFEST, "w", encoding="utf-8").write(man)
print("apkupdate.py: done")
