package com.nx819j.twrp.flasher;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.DialogInterface;
import android.content.res.AssetManager;
import android.content.res.ColorStateList;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.text.TextUtils;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;

import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * NX819J TWRP 卡刷 APK：在已获取 KernelSU/Magisk root 的系统内直接把内置的
 * TWRP recovery 片段写入当前槽位 vendor_boot（只替换 recovery 片段），
 * 无需电脑，也无需先进入 TWRP。
 */
public class MainActivity extends Activity {

    private static final int COLOR_BG = Color.parseColor("#0B0F14");
    private static final int COLOR_CARD = Color.parseColor("#151B23");
    private static final int COLOR_BORDER = Color.parseColor("#263140");
    private static final int COLOR_ACCENT = Color.parseColor("#2F81F7");
    private static final int COLOR_TEXT = Color.parseColor("#E6EDF3");
    private static final int COLOR_DIM = Color.parseColor("#8B98A8");
    private static final int COLOR_SUCCESS = Color.parseColor("#3FB950");
    private static final int COLOR_ERROR = Color.parseColor("#F85149");

    private static final String STAGE_DIR = "/data/local/tmp/nx819j-twrp-apk";
    private static final String ASSET_PAYLOAD = "recovery.cpio.lz4";
    private static final String ASSET_META = "recovery.meta";
    private static final String ASSET_HELPER = "nx819j-vendorboot-update.bin";

    private final Handler mainHandler = new Handler(Looper.getMainLooper());
    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private final Map<String, String> meta = new LinkedHashMap<>();

    private TextView slotValue;
    private TextView statusText;
    private TextView logText;
    private ScrollView logScroll;
    private ProgressBar progressBar;
    private Button flashButton;
    private Button rebootButton;

    private volatile boolean busy = false;
    private volatile String backupPath = null;

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
        loadMetaAsset();
        setContentView(buildUi());
        refreshSlot();
    }

    @Override
    protected void onDestroy() {
        executor.shutdownNow();
        super.onDestroy();
    }

    @Override
    public void onBackPressed() {
        if (busy) {
            appendLog("正在刷入中，请勿退出或离开此界面…");
            return;
        }
        super.onBackPressed();
    }

    /* ------------------------------------------------------------------ */
    /* UI                                                                  */
    /* ------------------------------------------------------------------ */

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private GradientDrawable rounded(int fill, int stroke, float radiusDp) {
        GradientDrawable drawable = new GradientDrawable();
        drawable.setShape(GradientDrawable.RECTANGLE);
        drawable.setColor(fill);
        drawable.setCornerRadius(dp((int) radiusDp));
        if (stroke != 0) {
            drawable.setStroke(dp(1), stroke);
        }
        return drawable;
    }

    private TextView makeText(String text, float sp, int color, int style, boolean mono) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, sp);
        view.setTextColor(color);
        view.setTypeface(mono ? Typeface.MONOSPACE : Typeface.DEFAULT, style);
        view.setLineSpacing(dp(3), 1f);
        return view;
    }

    private View buildUi() {
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(COLOR_BG);
        root.setFitsSystemWindows(true);
        root.setPadding(dp(20), dp(16), dp(20), dp(16));

        TextView title = makeText("NX819J TWRP 卡刷", 24, COLOR_TEXT, Typeface.BOLD, false);
        root.addView(title);

        TextView subtitle = makeText("REDMAGIC 12 Pro+ · 无需电脑，系统内 root 直接刷入",
                13, COLOR_DIM, Typeface.NORMAL, false);
        LinearLayout.LayoutParams subLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        subLp.topMargin = dp(4);
        subLp.bottomMargin = dp(14);
        root.addView(subtitle, subLp);

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setBackground(rounded(COLOR_CARD, COLOR_BORDER, 14));
        card.setPadding(dp(16), dp(12), dp(16), dp(12));

        String version = meta.containsKey("version") ? meta.get("version") : "TWRP-3.7.1-17-NX819J";
        String sha = meta.containsKey("payload_sha256") ? meta.get("payload_sha256") : "";
        String shortSha = sha.length() > 16 ? sha.substring(0, 16) + "…" : (TextUtils.isEmpty(sha) ? "—" : sha);

        slotValue = addInfoRow(card, "当前槽位", "读取中…", false, false);
        addInfoRow(card, "设备", "NX819J · REDMAGIC 12 Pro+", false, false);
        addInfoRow(card, "镜像版本", version, false, false);
        addInfoRow(card, "片段 SHA-256", shortSha, true, false);
        addInfoRow(card, "备份目录", "/sdcard/TWRP/Backups/vendor_boot/", true, false);
        addInfoRow(card, "刷入方式", "通过 su（KernelSU / Magisk）写入当前槽位", false, true);
        root.addView(card);

        flashButton = new Button(this);
        flashButton.setText("刷入 TWRP Recovery");
        flashButton.setAllCaps(false);
        flashButton.setTextSize(TypedValue.COMPLEX_UNIT_SP, 17);
        flashButton.setTextColor(Color.WHITE);
        flashButton.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        flashButton.setBackground(rounded(COLOR_ACCENT, 0, 14));
        flashButton.setStateListAnimator(null);
        flashButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                confirmFlash();
            }
        });
        LinearLayout.LayoutParams flashLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(54));
        flashLp.topMargin = dp(16);
        root.addView(flashButton, flashLp);

        rebootButton = new Button(this);
        rebootButton.setText("重启到 Recovery");
        rebootButton.setAllCaps(false);
        rebootButton.setTextSize(TypedValue.COMPLEX_UNIT_SP, 16);
        rebootButton.setTextColor(COLOR_ACCENT);
        rebootButton.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        rebootButton.setBackground(rounded(COLOR_CARD, COLOR_ACCENT, 14));
        rebootButton.setStateListAnimator(null);
        rebootButton.setVisibility(View.GONE);
        rebootButton.setOnClickListener(new View.OnClickListener() {
            @Override
            public void onClick(View v) {
                confirmReboot();
            }
        });
        LinearLayout.LayoutParams rebootLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(50));
        rebootLp.topMargin = dp(10);
        root.addView(rebootButton, rebootLp);

        progressBar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progressBar.setMax(100);
        progressBar.setProgressTintList(ColorStateList.valueOf(COLOR_ACCENT));
        progressBar.setVisibility(View.GONE);
        LinearLayout.LayoutParams progLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, dp(6));
        progLp.topMargin = dp(14);
        root.addView(progressBar, progLp);

        statusText = makeText("准备就绪", 14, COLOR_TEXT, Typeface.BOLD, false);
        LinearLayout.LayoutParams statusLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        statusLp.topMargin = dp(12);
        statusLp.bottomMargin = dp(8);
        root.addView(statusText, statusLp);

        logScroll = new ScrollView(this);
        logScroll.setBackground(rounded(COLOR_CARD, COLOR_BORDER, 12));
        logScroll.setPadding(dp(12), dp(10), dp(12), dp(10));
        logScroll.setVerticalScrollBarEnabled(true);

        logText = makeText(
                "准备就绪。点击上方按钮开始刷入。\n\n"
                        + "• 刷入前自动备份当前槽位 vendor_boot 到内部存储\n"
                        + "• 只替换 recovery 片段，正常启动不受影响\n"
                        + "• 写入后自动回读校验，失败自动回滚\n"
                        + "• 首次点击需要在 KernelSU / Magisk 弹窗中授予 root 权限",
                12, Color.parseColor("#C9D4E0"), Typeface.NORMAL, true);
        logText.setTextIsSelectable(true);
        logScroll.addView(logText, new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        LinearLayout.LayoutParams logLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1f);
        root.addView(logScroll, logLp);

        return root;
    }

    private TextView addInfoRow(LinearLayout parent, String label, String value,
                                boolean monoValue, boolean last) {
        LinearLayout row = new LinearLayout(this);
        row.setOrientation(LinearLayout.HORIZONTAL);
        row.setGravity(Gravity.CENTER_VERTICAL);

        TextView labelView = makeText(label, 13, COLOR_DIM, Typeface.NORMAL, false);
        LinearLayout.LayoutParams labelLp = new LinearLayout.LayoutParams(
                dp(92), ViewGroup.LayoutParams.WRAP_CONTENT);
        row.addView(labelView, labelLp);

        TextView valueView = makeText(value, 13, COLOR_TEXT, Typeface.NORMAL, monoValue);
        LinearLayout.LayoutParams valueLp = new LinearLayout.LayoutParams(
                0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f);
        row.addView(valueView, valueLp);

        LinearLayout.LayoutParams rowLp = new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT);
        rowLp.topMargin = dp(7);
        rowLp.bottomMargin = last ? dp(1) : 0;
        parent.addView(row, rowLp);
        return valueView;
    }

    private void loadMetaAsset() {
        try {
            String text = readAssetText(ASSET_META);
            for (String line : text.split("\n")) {
                int idx = line.indexOf('=');
                if (idx > 0) {
                    meta.put(line.substring(0, idx).trim(), line.substring(idx + 1).trim());
                }
            }
        } catch (IOException ignored) {
            // 资源缺失时会在刷入阶段报错
        }
    }

    private void refreshSlot() {
        executor.execute(new Runnable() {
            @Override
            public void run() {
                String slot = runSimpleCommand("getprop", "ro.boot.slot_suffix");
                final String text = TextUtils.isEmpty(slot) ? "未知"
                        : slot + "（当前启动槽位）";
                mainHandler.post(new Runnable() {
                    @Override
                    public void run() {
                        if (slotValue != null) {
                            slotValue.setText(text);
                        }
                    }
                });
            }
        });
    }

    private void setStatus(final String text) {
        setStatus(text, COLOR_TEXT);
    }

    private void setStatus(final String text, final int color) {
        mainHandler.post(new Runnable() {
            @Override
            public void run() {
                statusText.setText(text);
                statusText.setTextColor(color);
            }
        });
    }

    private void setProgress(final int percent, final String status) {
        mainHandler.post(new Runnable() {
            @Override
            public void run() {
                progressBar.setVisibility(View.VISIBLE);
                if (percent < 0) {
                    progressBar.setIndeterminate(true);
                } else {
                    progressBar.setIndeterminate(false);
                    progressBar.setProgress(percent);
                }
                if (status != null) {
                    statusText.setText(status);
                }
            }
        });
    }

    private void appendLog(String line) {
        if (TextUtils.isEmpty(line)) {
            return;
        }
        if (!TextUtils.isEmpty(logText.getText())) {
            logText.append("\n" + line);
        } else {
            logText.append(line);
        }
        logScroll.post(new Runnable() {
            @Override
            public void run() {
                logScroll.fullScroll(View.FOCUS_DOWN);
            }
        });
    }

    private void postLog(final String line) {
        mainHandler.post(new Runnable() {
            @Override
            public void run() {
                appendLog(line);
            }
        });
    }

    private void clearLog() {
        logText.setText("");
    }

    private void showDialog(String title, String message, String positive,
                            DialogInterface.OnClickListener onPositive) {
        AlertDialog.Builder builder = new AlertDialog.Builder(this);
        builder.setTitle(title);
        builder.setMessage(message);
        builder.setNegativeButton("取消", null);
        if (positive != null) {
            builder.setPositiveButton(positive, onPositive);
        } else {
            builder.setPositiveButton("确定", null);
        }
        builder.show();
    }

    /* ------------------------------------------------------------------ */
    /* 刷入流程                                                            */
    /* ------------------------------------------------------------------ */

    private void confirmFlash() {
        if (busy) {
            return;
        }
        String version = meta.containsKey("version") ? meta.get("version") : "TWRP";
        String message = "将把当前槽位 vendor_boot 中的 recovery 片段替换为：\n"
                + version + "\n\n"
                + "• 写入前自动备份原 vendor_boot 到 /sdcard/TWRP/Backups/vendor_boot/\n"
                + "• 仅替换 recovery 片段，正常启动不受影响\n"
                + "• 写入后回读校验，失败自动恢复原镜像\n"
                + "• 需要 root 权限（通过 su 执行）\n\n确认开始刷入？";
        showDialog("刷入 TWRP Recovery", message, "开始刷入",
                new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        startFlash();
                    }
                });
    }

    private void startFlash() {
        if (busy) {
            return;
        }
        busy = true;
        backupPath = null;
        clearLog();
        flashButton.setEnabled(false);
        flashButton.setAlpha(0.5f);
        rebootButton.setVisibility(View.GONE);
        progressBar.setVisibility(View.VISIBLE);
        progressBar.setIndeterminate(true);
        setStatus("正在请求 root 权限…");
        appendLog("=== 开始刷入 " + Build.MODEL + " ===");
        executor.execute(new Runnable() {
            @Override
            public void run() {
                doFlash();
            }
        });
    }

    private void finishWithError(final String message) {
        mainHandler.post(new Runnable() {
            @Override
            public void run() {
                busy = false;
                progressBar.setVisibility(View.GONE);
                flashButton.setEnabled(true);
                flashButton.setAlpha(1f);
                statusText.setText("刷入失败");
                statusText.setTextColor(COLOR_ERROR);
                appendLog("错误: " + message);
                showDialog("刷入失败", message, null, null);
            }
        });
    }

    private void doFlash() {
        boolean rootOk = false;
        boolean stageCreated = false;
        try {
            if (!"NX819J".equals(Build.DEVICE)) {
                throw new Exception("此 APK 仅适用于 NX819J（当前设备: " + Build.DEVICE + "）");
            }

            setProgress(-1, "正在请求 root 权限…");
            CommandResult id = runSu("id", null, null);
            if (id.rc != 0 || !id.output.contains("uid=0")) {
                throw new Exception("未获取 root 权限，请在 KernelSU / Magisk 弹窗中允许本应用");
            }
            rootOk = true;
            postLog("root 权限正常: " + id.output.trim());

            setProgress(-1, "正在部署更新器…");
            CommandResult prep = runSu("rm -rf '" + STAGE_DIR + "' && mkdir -p '" + STAGE_DIR + "'",
                    null, null);
            if (prep.rc != 0) {
                throw new Exception("无法创建临时目录 " + STAGE_DIR + ": " + prep.output.trim());
            }
            stageCreated = true;

            pushAsset(ASSET_META, STAGE_DIR + "/recovery.meta", 0, null);
            long payloadSize = parseLong(meta.get("payload_size"), 0);
            pushAsset(ASSET_HELPER, STAGE_DIR + "/nx819j-vendorboot-update", 0, null);
            CommandResult chmod = runSu("chmod 0755 '" + STAGE_DIR + "/nx819j-vendorboot-update'",
                    null, null);
            if (chmod.rc != 0) {
                throw new Exception("无法设置更新器权限: " + chmod.output.trim());
            }

            postLog(String.format(java.util.Locale.US, "正在解压 recovery 片段 (%.1f MiB)…",
                    payloadSize / 1048576.0));
            pushAsset(ASSET_PAYLOAD, STAGE_DIR + "/recovery.cpio.lz4", payloadSize,
                    "正在解压恢复镜像");

            setProgress(-1, "正在校验并刷入 vendor_boot…");
            postLog("开始执行更新器…");
            OutputLineCallback lineCallback = new OutputLineCallback() {
                @Override
                public void onLine(String line) {
                    if (line.startsWith("已备份当前 vendor_boot:")) {
                        backupPath = line.substring(line.indexOf(':') + 1).trim();
                    }
                    postLog(line);
                }
            };
            String installCmd = "'" + STAGE_DIR + "/nx819j-vendorboot-update'"
                    + " --install --allow-system"
                    + " '" + STAGE_DIR + "/recovery.cpio.lz4'"
                    + " '" + STAGE_DIR + "/recovery.meta'";
            CommandResult result = runSu(installCmd, null, lineCallback);
            if (result.rc != 0) {
                throw new Exception("更新器失败（退出码 " + result.rc + "），请查看上方日志");
            }

            cleanupStage();
            stageCreated = false;
            postLog("临时文件已清理");
            mainHandler.post(new Runnable() {
                @Override
                public void run() {
                    busy = false;
                    progressBar.setVisibility(View.GONE);
                    statusText.setText("刷入完成 · 回读校验通过");
                    statusText.setTextColor(COLOR_SUCCESS);
                    flashButton.setEnabled(true);
                    flashButton.setAlpha(1f);
                    rebootButton.setEnabled(true);
                    rebootButton.setAlpha(1f);
                    rebootButton.setVisibility(View.VISIBLE);
                    String msg = "新版 TWRP 已写入当前槽位 vendor_boot，回读校验通过。\n\n"
                            + (backupPath != null ? "原镜像已备份到：\n" + backupPath + "\n\n" : "")
                            + "是否立即重启到 Recovery？";
                    AlertDialog.Builder builder = new AlertDialog.Builder(MainActivity.this);
                    builder.setTitle("刷入成功");
                    builder.setMessage(msg);
                    builder.setNegativeButton("稍后", null);
                    builder.setPositiveButton("重启到 Recovery",
                            new DialogInterface.OnClickListener() {
                                @Override
                                public void onClick(DialogInterface dialog, int which) {
                                    doReboot();
                                }
                            });
                    builder.show();
                }
            });
        } catch (Exception e) {
            final String message = e.getMessage() != null ? e.getMessage() : e.toString();
            if (rootOk && stageCreated) {
                cleanupStage();
            }
            finishWithError(message);
        }
    }

    private void cleanupStage() {
        try {
            runSu("rm -rf '" + STAGE_DIR + "'", null, null);
        } catch (Exception ignored) {
            // 清理失败不影响刷入结果
        }
    }

    private void pushAsset(String assetName, String remotePath, long totalBytes,
                           final String label) throws Exception {
        Process process = new ProcessBuilder("su", "-c", "cat > '" + remotePath + "'")
                .redirectErrorStream(true).start();
        final StringBuilder err = new StringBuilder();
        Thread drain = new Thread(new Runnable() {
            @Override
            public void run() {
                try (BufferedReader reader = new BufferedReader(
                        new InputStreamReader(process.getInputStream(), StandardCharsets.UTF_8))) {
                    String line;
                    while ((line = reader.readLine()) != null) {
                        if (err.length() < 2048) {
                            err.append(line).append('\n');
                        }
                    }
                } catch (IOException ignored) {
                }
            }
        });
        drain.start();

        AssetManager assets = getAssets();
        try (InputStream in = assets.open(assetName);
             OutputStream out = process.getOutputStream()) {
            byte[] buffer = new byte[256 * 1024];
            long done = 0;
            long lastShown = 0;
            int read;
            while ((read = in.read(buffer)) > 0) {
                out.write(buffer, 0, read);
                done += read;
                if (totalBytes > 0) {
                    if (done - lastShown >= 2 * 1024 * 1024 || done == totalBytes) {
                        lastShown = done;
                        int pct = (int) Math.min(100, done * 100 / totalBytes);
                        setProgress(pct, label + "… " + pct + "%");
                    }
                }
            }
            out.flush();
        }
        int rc = process.waitFor();
        drain.join();
        if (rc != 0) {
            throw new Exception("写入临时文件失败 (" + remotePath + ", rc=" + rc + "): "
                    + err.toString().trim());
        }
    }

    /* ------------------------------------------------------------------ */
    /* root / 命令执行                                                     */
    /* ------------------------------------------------------------------ */

    private interface OutputLineCallback {
        void onLine(String line);
    }

    private static final class CommandResult {
        final int rc;
        final String output;

        CommandResult(int rc, String output) {
            this.rc = rc;
            this.output = output;
        }
    }

    private CommandResult runSu(String command, InputStream stdin,
                                OutputLineCallback callback) throws Exception {
        Process process = new ProcessBuilder("su", "-c", command)
                .redirectErrorStream(true).start();
        try {
            OutputStream out = process.getOutputStream();
            out.close();
        } catch (IOException ignored) {
        }
        StringBuilder all = new StringBuilder();
        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(process.getInputStream(), StandardCharsets.UTF_8))) {
            String line;
            while ((line = reader.readLine()) != null) {
                all.append(line).append('\n');
                if (callback != null) {
                    callback.onLine(line);
                }
            }
        }
        int rc = process.waitFor();
        return new CommandResult(rc, all.toString());
    }

    private String runSimpleCommand(String... args) {
        Process process = null;
        try {
            process = new ProcessBuilder(args).redirectErrorStream(true).start();
            StringBuilder sb = new StringBuilder();
            try (BufferedReader reader = new BufferedReader(
                    new InputStreamReader(process.getInputStream(), StandardCharsets.UTF_8))) {
                String line;
                while ((line = reader.readLine()) != null) {
                    if (sb.length() > 0) {
                        sb.append('\n');
                    }
                    sb.append(line);
                }
            }
            process.waitFor();
            return sb.toString().trim();
        } catch (Exception e) {
            return "";
        } finally {
            if (process != null) {
                process.destroy();
            }
        }
    }

    private String readAssetText(String name) throws IOException {
        try (InputStream in = getAssets().open(name)) {
            byte[] data = new byte[4096];
            int len = 0;
            int n;
            while ((n = in.read(data, len, data.length - len)) > 0) {
                len += n;
                if (len == data.length) {
                    break;
                }
            }
            return new String(data, 0, len, StandardCharsets.UTF_8);
        }
    }

    private static long parseLong(String value, long fallback) {
        if (value == null) {
            return fallback;
        }
        try {
            return Long.parseLong(value.trim());
        } catch (NumberFormatException e) {
            return fallback;
        }
    }

    private void confirmReboot() {
        if (busy) {
            return;
        }
        showDialog("重启到 Recovery", "将重启设备到 Recovery（TWRP）。", "重启",
                new DialogInterface.OnClickListener() {
                    @Override
                    public void onClick(DialogInterface dialog, int which) {
                        doReboot();
                    }
                });
    }

    private void doReboot() {
        if (busy) {
            return;
        }
        busy = true;
        rebootButton.setEnabled(false);
        setStatus("正在重启到 Recovery…");
        executor.execute(new Runnable() {
            @Override
            public void run() {
                try {
                    CommandResult result = runSu("reboot recovery", null, null);
                    if (result.rc != 0) {
                        mainHandler.post(new Runnable() {
                            @Override
                            public void run() {
                                busy = false;
                                rebootButton.setEnabled(true);
                                setStatus("重启失败", COLOR_ERROR);
                                appendLog("重启失败，请手动重启到 Recovery");
                            }
                        });
                    }
                } catch (Exception e) {
                    final String message = e.getMessage() != null ? e.getMessage() : e.toString();
                    mainHandler.post(new Runnable() {
                        @Override
                        public void run() {
                            busy = false;
                            rebootButton.setEnabled(true);
                            setStatus("重启失败", COLOR_ERROR);
                            appendLog("重启失败: " + message);
                        }
                    });
                }
            }
        });
    }
}
