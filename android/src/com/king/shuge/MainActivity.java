package com.king.shuge;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Color;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.view.KeyEvent;
import android.view.View;
import android.view.ViewGroup;
import android.view.Window;
import android.webkit.PermissionRequest;
import android.webkit.ValueCallback;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import java.io.ByteArrayInputStream;
import java.io.File;
import java.util.Arrays;

/**
 * 一层 WebView 壳：界面是 android/ui 里的手机端页面（搜索 / 下载 / 我的），
 * 数据由内置内核提供；封面、下载目录、打开文件这类需要系统能力的事在 Java 侧实现。
 */
public final class MainActivity extends Activity {
    private static final int REQ_STORAGE = 1001;
    static final String START_URL = "file:///android_asset/ui/index.html";

    private WebView webView;
    private Api api;
    private Covers covers;
    private Kernel kernel;
    private volatile String bootError = "";

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        ShugeApp.install(this);
        Store store = new Store(this);
        covers = new Covers(this);
        Jobs jobs;
        try {
            kernel = Kernel.create(this);
            jobs = new Jobs(kernel, store, getCacheDir());
            api = new Api(this, store, kernel, jobs, covers);
        } catch (Exception e) {
            bootError = e.getMessage() == null ? e.toString() : e.getMessage();
            jobs = null;
        }

        webView = new WebView(this);
        webView.setBackgroundColor(Color.parseColor("#F6F5F1"));
        webView.setLayoutParams(new ViewGroup.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        WebSettings settings = webView.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(true);
        settings.setAllowContentAccess(true);
        settings.setAllowFileAccessFromFileURLs(true);
        settings.setAllowUniversalAccessFromFileURLs(false);
        settings.setLoadWithOverviewMode(false);
        settings.setUseWideViewPort(false);
        settings.setBuiltInZoomControls(false);
        settings.setDisplayZoomControls(false);
        settings.setSupportZoom(false);
        settings.setMediaPlaybackRequiresUserGesture(false);
        settings.setDatabaseEnabled(true);
        settings.setCacheMode(WebSettings.LOAD_DEFAULT);
        settings.setUserAgentString(settings.getUserAgentString() + " Shuge/" + Api.APP_VERSION + " Android");
        if (Build.VERSION.SDK_INT >= 21) {
            // http 镜像（有几条线路是明文）与 https 混用时不要被拦
            settings.setMixedContentMode(WebSettings.MIXED_CONTENT_ALWAYS_ALLOW);
        }
        WebView.setWebContentsDebuggingEnabled(false);

        if (api != null) {
            webView.addJavascriptInterface(new Bridge(this, api, webView), "Shuge");
        }

        webView.setWebViewClient(new WebViewClient() {
            @Override
            public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest request) {
                Uri uri = request.getUrl();
                String url = uri == null ? "" : uri.toString();
                if (url.contains("/api/cover")) {
                    return serveCover(uri);
                }
                return super.shouldInterceptRequest(view, request);
            }

            @Override
            public boolean shouldOverrideUrlLoading(WebView view, String url) {
                if (url != null && (url.startsWith("http://") || url.startsWith("https://"))) {
                    openExternal(url);
                    return true;
                }
                return false;
            }

            @Override
            public void onPageFinished(WebView view, String url) {
                super.onPageFinished(view, url);
                if (!bootError.isEmpty()) {
                    String json = bootError.replace("\\", "\\\\").replace("'", "\\'");
                    view.evaluateJavascript(
                            "window.toast && toast('内置组件不可用：" + json + "', 'err', true)", null);
                }
            }
        });

        webView.setWebChromeClient(new WebChromeClient() {
            @Override
            public void onPermissionRequest(PermissionRequest request) {
                request.deny();
            }
        });

        setContentView(webView);
        applyChrome(false);
        webView.loadUrl(START_URL);
        ensureStoragePermission();
        selfTest();
    }

    /**
     * 起一个后台自检：真正跑一次内核。Android 上"能不能执行内置组件"
     * 受机型和系统策略影响，早点把失败原因说清楚，别让用户对着空白界面猜。
     */
    private void selfTest() {
        if (kernel == null) return;
        new Thread(new Runnable() {
            @Override
            public void run() {
                String problem = "";
                try {
                    Kernel.Result result = kernel.run(Arrays.asList("version"), "", "", 30);
                    if (result.code != 0) {
                        problem = "内置组件返回错误码 " + result.code
                                + (result.message().isEmpty() ? "" : "：" + result.message());
                    }
                } catch (Exception e) {
                    problem = "内置组件无法启动：" + (e.getMessage() == null ? e.toString() : e.getMessage());
                }
                if (problem.isEmpty()) return;
                bootError = problem;
                final String message = problem.replace("\\", "\\\\").replace("'", "\\'");
                runOnUiThread(new Runnable() {
                    @Override
                    public void run() {
                        webView.evaluateJavascript(
                                "window.toast && toast('" + message + "', 'err', true)", null);
                    }
                });
            }
        }, "kernel-selftest").start();
    }

    /** 封面走本地缓存，命中就不再问网络。 */
    private WebResourceResponse serveCover(Uri uri) {
        try {
            String coverUrl = uri.getQueryParameter("u");
            String ref = uri.getQueryParameter("ref");
            if (ref == null) ref = uri.getQueryParameter("id");
            if (coverUrl == null || coverUrl.isEmpty()) return notFound();
            if (coverUrl.startsWith("/")) {
                coverUrl = new Store(this).domain() + coverUrl;
            }
            byte[] data = covers.read("id:" + (ref == null ? "" : ref), coverUrl,
                    new Store(this).domain(), new Store(this).proxy());
            if (data == null) return notFound();
            return new WebResourceResponse("image/jpeg", null, new ByteArrayInputStream(data));
        } catch (Exception e) {
            return notFound();
        }
    }

    private static WebResourceResponse notFound() {
        return new WebResourceResponse("image/png", null, new ByteArrayInputStream(new byte[0]));
    }

    boolean ensureStoragePermission() {
        if (Build.VERSION.SDK_INT >= 29) return ShugePaths.canWritePublic();
        if (checkSelfPermission(Manifest.permission.WRITE_EXTERNAL_STORAGE) == PackageManager.PERMISSION_GRANTED) {
            return true;
        }
        requestPermissions(new String[]{
                Manifest.permission.WRITE_EXTERNAL_STORAGE,
                Manifest.permission.READ_EXTERNAL_STORAGE}, REQ_STORAGE);
        return false;
    }

    /** 状态栏、导航栏跟着界面主题走（浅色用深色图标，深色用浅色图标）。 */
    void applyChrome(boolean dark) {
        if (Build.VERSION.SDK_INT < 21) return;
        Window window = getWindow();
        int bar = Color.parseColor(dark ? "#101312" : "#F6F5F1");
        window.setStatusBarColor(bar);
        window.setNavigationBarColor(bar);
        View decor = window.getDecorView();
        int flags = decor.getSystemUiVisibility();
        if (dark) {
            flags &= ~View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR;
            if (Build.VERSION.SDK_INT >= 26) flags &= ~View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
        } else {
            flags |= View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR;
            if (Build.VERSION.SDK_INT >= 26) flags |= View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR;
        }
        decor.setSystemUiVisibility(flags);
    }

    void openExternal(String url) {
        try {
            Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
            startActivity(intent);
        } catch (Exception ignored) {
        }
    }

    @Override
    public boolean onKeyDown(int keyCode, KeyEvent event) {
        if (keyCode == KeyEvent.KEYCODE_BACK && webView != null) {
            webView.evaluateJavascript(
                    "(function(){ try { return !!(window.ShugeGoBack && window.ShugeGoBack()); } catch(e) { return false; } })()",
                    new ValueCallback<String>() {
                        @Override
                        public void onReceiveValue(String value) {
                            if (!"true".equals(value)) finish();
                        }
                    });
            return true;
        }
        return super.onKeyDown(keyCode, event);
    }

    @Override
    protected void onDestroy() {
        if (webView != null) {
            webView.setWebChromeClient(null);
            webView.destroy();
        }
        super.onDestroy();
    }

    /** 供调试：把日志写到应用外部目录，用户可以直接取出来。 */
    static void log(String message) {
        try {
            File dir = new File(ShugePaths.fallbackBooksDir().getParentFile(), "logs");
            //noinspection ResultOfMethodCallIgnored
            dir.mkdirs();
            File file = new File(dir, "app.log");
            java.io.FileWriter writer = new java.io.FileWriter(file, true);
            writer.write(String.format("%1$tF %1$tT %2$s\n", System.currentTimeMillis(), message));
            writer.close();
        } catch (Exception ignored) {
        }
    }
}
