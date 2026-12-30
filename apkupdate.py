#!/usr/bin/env python3
"""Yuki: in-app APK update (run after widget.py, before the Gradle build).

On launch the app reads version.txt from the `latest` release. If it is newer
than the installed versionCode: dialog -> download -> Android installer.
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
import android.app.AlertDialog;
import android.app.ProgressDialog;
import android.content.Intent;
import android.net.Uri;
import androidx.core.content.FileProvider;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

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

    public static void check(final Activity a) {
        check(a, false);
    }

    public static void check(final Activity a, final boolean manual) {
        new Thread(() -> {
            try {
                long latest;
                try (InputStream in = open("version.txt").getInputStream()) {
                    byte[] b = new byte[32];
                    int n = in.read(b);
                    latest = Long.parseLong(new String(b, 0, n, "UTF-8").trim());
                }
                long mine = a.getPackageManager().getPackageInfo(a.getPackageName(), 0).versionCode;
                if (latest <= mine) {
                    if (manual) toast(a, "You have the latest version (1." + mine + ")");
                    return;
                }
                a.runOnUiThread(() -> {
                    if (a.isFinishing()) return;
                    new AlertDialog.Builder(a)
                        .setTitle("New update")
                        .setMessage("Yuki 1." + latest + " is ready.")
                        .setPositiveButton("Update", (d, w) -> download(a))
                        .setNegativeButton("Later", null)
                        .show();
                });
            } catch (Exception e) {
                android.util.Log.w("YukiUpdate", "check failed", e);
                if (manual) toast(a, "Update check failed: " + e.getMessage());
            }
        }).start();
    }

    private static void download(final Activity a) {
        final ProgressDialog p = new ProgressDialog(a);
        p.setMessage("Downloading...");
        p.setProgressStyle(ProgressDialog.STYLE_HORIZONTAL);
        p.setCancelable(false);
        p.show();
        new Thread(() -> {
            try {
                File f = new File(a.getCacheDir(), "yuki-update.apk");
                HttpURLConnection c = open("app-debug.apk");
                long total = c.getContentLength(), done = 0;
                try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(f)) {
                    byte[] b = new byte[65536];
                    int n;
                    while ((n = in.read(b)) != -1) {
                        out.write(b, 0, n);
                        done += n;
                        if (total > 0) {
                            final int pc = (int) (done * 100 / total);
                            a.runOnUiThread(() -> p.setProgress(pc));
                        }
                    }
                }
                if (total > 0 && done != total) throw new Exception("incomplete download");
                a.runOnUiThread(() -> {
                    p.dismiss();
                    Uri uri = FileProvider.getUriForFile(a, a.getPackageName() + ".fileprovider", f);
                    a.startActivity(new Intent(Intent.ACTION_VIEW)
                        .setDataAndType(uri, "application/vnd.android.package-archive")
                        .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION));
                });
            } catch (Exception e) {
                a.runOnUiThread(() -> {
                    p.dismiss();
                    android.widget.Toast.makeText(a, "Update failed: " + e.getMessage(), 1).show();
                });
            }
        }).start();
    }
}
'''
PLUGIN = r'''package __PKG__;

import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;

@CapacitorPlugin(name = "YukiUpdate")
public class YukiUpdatePlugin extends Plugin {
    @PluginMethod
    public void now(PluginCall call) {
        YukiUpdate.check(getActivity(), true);
        call.resolve();
    }
}
'''
with open(os.path.join(os.path.dirname(main), "YukiUpdatePlugin.java"), "w", encoding="utf-8") as f:
    f.write(PLUGIN.replace("__PKG__", pkg))

with open(os.path.join(os.path.dirname(main), "YukiUpdate.java"), "w", encoding="utf-8") as f:
    f.write(JAVA.replace("__PKG__", pkg).replace("__REL__", REL))

if "YukiUpdate.check" not in src:
    hook = "super.onCreate(savedInstanceState);"
    if hook not in src:
        raise SystemExit("apkupdate.py: onCreate not found in MainActivity")
    src = src.replace(hook, "registerPlugin(YukiUpdatePlugin.class);\n        " + hook + "\n        YukiUpdate.check(this);", 1)
    open(main, "w", encoding="utf-8").write(src)

man = open(MANIFEST, encoding="utf-8").read()
if "REQUEST_INSTALL_PACKAGES" not in man:
    man = man.replace("<application", '<uses-permission android:name="android.permission.REQUEST_INSTALL_PACKAGES"/>\n    <application', 1)
    open(MANIFEST, "w", encoding="utf-8").write(man)
print("apkupdate.py: done")
