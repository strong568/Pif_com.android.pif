package com.pif.updater;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageInstaller;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;

public class GitHubChecker {
    public static final String API_URL =
            "https://api.github.com/repos/strong568/Pif_com.android.pif/releases/latest";

    public static class ReleaseInfo {
        public final String tagName;
        public final String apkName;
        public final String apkUrl;

        public ReleaseInfo(String tagName, String apkName, String apkUrl) {
            this.tagName = tagName;
            this.apkName = apkName;
            this.apkUrl = apkUrl;
        }
    }

    public static String getCurrentVersion(Context ctx) {
        try {
            PackageInfo pi = ctx.getPackageManager().getPackageInfo(ctx.getPackageName(), 0);
            return pi.versionName != null ? pi.versionName : "0";
        } catch (Exception e) {
            return "0";
        }
    }

    public static String normalize(String v) {
        if (v == null) return "";
        v = v.trim();
        if (v.startsWith("v") || v.startsWith("V")) {
            return v.substring(1);
        }
        return v;
    }

    public static boolean isNewer(Context ctx, String latestTag) {
        String latest = normalize(latestTag);
        String current = normalize(getCurrentVersion(ctx));
        return !latest.isEmpty() && !latest.equals(current);
    }

    private static HttpURLConnection openConnection(String urlStr) throws Exception {
        String currentUrl = urlStr;
        for (int i = 0; i < 5; i++) {
            URL url = new URL(currentUrl);
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setInstanceFollowRedirects(false);
            conn.setConnectTimeout(15000);
            conn.setReadTimeout(20000);
            conn.setRequestProperty("User-Agent", "PIF-Updater");
            conn.setRequestProperty("Accept", "application/vnd.github+json");

            int code = conn.getResponseCode();
            if (code == 301 || code == 302 || code == 303 || code == 307 || code == 308) {
                String loc = conn.getHeaderField("Location");
                conn.disconnect();
                if (loc == null) throw new Exception("Redirect không hợp lệ");
                currentUrl = new URL(url, loc).toString();
                continue;
            }
            if (code < 200 || code >= 300) {
                conn.disconnect();
                throw new Exception("HTTP lỗi: " + code);
            }
            return conn;
        }
        throw new Exception("Quá nhiều lần chuyển hướng HTTP");
    }

    public static ReleaseInfo fetchLatest() throws Exception {
        HttpURLConnection conn = openConnection(API_URL);
        try (BufferedReader br = new BufferedReader(new InputStreamReader(conn.getInputStream()))) {
            StringBuilder sb = new StringBuilder();
            String line;
            while ((line = br.readLine()) != null) {
                sb.append(line);
            }
            JSONObject obj = new JSONObject(sb.toString());
            String tag = obj.optString("tag_name", "");
            JSONArray assets = obj.optJSONArray("assets");
            if (assets != null) {
                for (int i = 0; i < assets.length(); i++) {
                    JSONObject asset = assets.getJSONObject(i);
                    String name = asset.optString("name", "");
                    if (name.toLowerCase().endsWith(".apk")) {
                        String dlUrl = asset.optString("browser_download_url", "");
                        if (!dlUrl.isEmpty()) {
                            return new ReleaseInfo(tag, name, dlUrl);
                        }
                    }
                }
            }
            return null;
        } finally {
            conn.disconnect();
        }
    }

    public static void downloadAndInstall(Context ctx, String apkUrl) throws Exception {
        PackageInstaller installer = ctx.getPackageManager().getPackageInstaller();
        PackageInstaller.SessionParams params =
                new PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL);
        int sessionId = installer.createSession(params);
        PackageInstaller.Session session = null;
        HttpURLConnection conn = null;

        try {
            session = installer.openSession(sessionId);
            conn = openConnection(apkUrl);
            try (InputStream in = conn.getInputStream();
                 OutputStream out = session.openWrite("pif_update.apk", 0, -1)) {
                byte[] buf = new byte[16384];
                int len;
                while ((len = in.read(buf)) != -1) {
                    out.write(buf, 0, len);
                }
                session.fsync(out);
            }

            Intent intent = new Intent(ctx, InstallReceiver.class);
            int flags = PendingIntent.FLAG_UPDATE_CURRENT;
            if (Build.VERSION.SDK_INT >= 31) {
                flags |= PendingIntent.FLAG_MUTABLE;
            }
            PendingIntent pi = PendingIntent.getBroadcast(ctx, sessionId, intent, flags);
            session.commit(pi.getIntentSender());
        } catch (Exception e) {
            if (session != null) {
                session.abandon();
            }
            throw e;
        } finally {
            if (conn != null) conn.disconnect();
            if (session != null) session.close();
        }
    }
}
