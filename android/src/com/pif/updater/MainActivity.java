package com.pif.updater;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.Settings;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

public class MainActivity extends Activity {
    private TextView statusText;
    private Button checkBtn;
    private Button installBtn;
    private GitHubChecker.ReleaseInfo latestInfo;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);

        ScrollView scroll = new ScrollView(this);
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setPadding(48, 64, 48, 64);

        TextView title = new TextView(this);
        title.setText("PIF Auto-Updater");
        title.setTextSize(22f);
        layout.addView(title);

        statusText = new TextView(this);
        statusText.setPadding(0, 32, 0, 32);
        statusText.setTextSize(15f);
        statusText.setText("Phiên bản đang cài: " + GitHubChecker.getCurrentVersion(this)
                + "\nĐang kiểm tra GitHub...");
        layout.addView(statusText);

        checkBtn = new Button(this);
        checkBtn.setText("Kiểm tra bản mới");
        checkBtn.setOnClickListener(v -> checkUpdate(false));
        layout.addView(checkBtn);

        installBtn = new Button(this);
        installBtn.setText("Tải và cập nhật ngay");
        installBtn.setEnabled(false);
        installBtn.setOnClickListener(v -> startInstall());
        layout.addView(installBtn);

        Button permBtn = new Button(this);
        permBtn.setText("Mở quyền cài đặt ứng dụng");
        permBtn.setOnClickListener(v -> openInstallPermission());
        layout.addView(permBtn);

        scroll.addView(layout);
        setContentView(scroll);

        if (Build.VERSION.SDK_INT >= 33
                && checkSelfPermission("android.permission.POST_NOTIFICATIONS") != 0) {
            requestPermissions(new String[]{"android.permission.POST_NOTIFICATIONS"}, 100);
        }

        UpdateJobService.schedule(this);
        boolean autoInstall = getIntent().getBooleanExtra("auto_install", false);
        checkUpdate(autoInstall);
    }

    private void openInstallPermission() {
        if (Build.VERSION.SDK_INT >= 26) {
            Intent i = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:" + getPackageName()));
            startActivity(i);
        }
    }

    private void checkUpdate(boolean autoInstall) {
        checkBtn.setEnabled(false);
        installBtn.setEnabled(false);
        String current = GitHubChecker.getCurrentVersion(this);
        statusText.setText("Phiên bản đang cài: " + current + "\nĐang kết nối GitHub...");

        new Thread(() -> {
            try {
                GitHubChecker.ReleaseInfo info = GitHubChecker.fetchLatest();
                latestInfo = info;
                runOnUiThread(() -> {
                    checkBtn.setEnabled(true);
                    if (info == null) {
                        statusText.setText("Phiên bản đang cài: " + current
                                + "\nKhông tìm thấy tệp APK nào trên GitHub Releases.");
                        return;
                    }
                    boolean hasNew = GitHubChecker.isNewer(this, info.tagName);
                    statusText.setText("Phiên bản đang cài: " + current
                            + "\nBản mới nhất trên GitHub: " + info.tagName
                            + "\nTệp: " + info.apkName
                            + "\n\nTrạng thái: " + (hasNew ? "Có bản cập nhật mới!" : "Đang ở bản mới nhất."));
                    installBtn.setEnabled(true);
                    if (autoInstall && hasNew) {
                        startInstall();
                    }
                });
            } catch (Exception e) {
                runOnUiThread(() -> {
                    checkBtn.setEnabled(true);
                    statusText.setText("Phiên bản đang cài: " + current
                            + "\nLỗi kiểm tra GitHub: " + e.getMessage());
                });
            }
        }).start();
    }

    private void startInstall() {
        if (latestInfo == null) return;
        if (Build.VERSION.SDK_INT >= 26 && !getPackageManager().canRequestPackageInstalls()) {
            statusText.append("\n\nVui lòng bật quyền cài đặt từ nguồn này rồi quay lại.");
            openInstallPermission();
            return;
        }
        installBtn.setEnabled(false);
        statusText.append("\n\nĐang tải " + latestInfo.apkName + "...");

        new Thread(() -> {
            try {
                GitHubChecker.downloadAndInstall(this, latestInfo.apkUrl);
                runOnUiThread(() -> statusText.append("\nĐã tải xong. Hãy bấm Cập nhật trên hộp thoại hệ thống."));
            } catch (Exception e) {
                runOnUiThread(() -> {
                    installBtn.setEnabled(true);
                    statusText.append("\nLỗi tải/cài đặt: " + e.getMessage());
                });
            }
        }).start();
    }
}
