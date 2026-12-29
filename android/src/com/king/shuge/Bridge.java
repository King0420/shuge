package com.king.shuge;

import android.os.Handler;
import android.os.Looper;
import android.util.Base64;
import android.webkit.JavascriptInterface;
import android.webkit.WebView;

import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * JS 与 Java 之间的桥：页面通过 window.Shuge 调本地接口，
 * 参数、路径、返回 JSON 与桌面版的 HTTP 接口保持同一套约定。
 */
final class Bridge {
    private final MainActivity activity;
    private final Api api;
    private final WebView webView;
    private final Handler main = new Handler(Looper.getMainLooper());
    // 4 路并发：搜索慢的时候不挡住 /api/jobs 轮询
    private final ExecutorService pool = Executors.newFixedThreadPool(4);

    Bridge(MainActivity activity, Api api, WebView webView) {
        this.activity = activity;
        this.api = api;
        this.webView = webView;
    }

    @JavascriptInterface
    public void request(final String id, final String path, final String method, final String body) {
        pool.submit(new Runnable() {
            @Override
            public void run() {
                if ("/api/quit".equals(path.split("\\?")[0])) {
                    main.post(new Runnable() {
                        @Override
                        public void run() {
                            activity.finish();
                        }
                    });
                }
                String result = api.handle(path, method, body);
                final String encoded = Base64.encodeToString(result.getBytes(java.nio.charset.Charset.forName("UTF-8")),
                        Base64.NO_WRAP);
                main.post(new Runnable() {
                    @Override
                    public void run() {
                        webView.evaluateJavascript(
                                "window.__shugeCb && window.__shugeCb('" + id + "','" + encoded + "')", null);
                    }
                });
            }
        });
    }

    /** 下载前需要存储权限时由前端触发（Android 6+ 运行时授权）。 */
    @JavascriptInterface
    public boolean ensureStorage() {
        return activity.ensureStoragePermission();
    }

    @JavascriptInterface
    public String platform() {
        return "android";
    }

    @JavascriptInterface
    public String version() {
        return Api.APP_VERSION;
    }

    @JavascriptInterface
    public void openExternal(final String url) {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                activity.openExternal(url);
            }
        });
    }

    /** 跟随界面的深浅色，把状态栏/导航栏一起换掉，否则深色下会留一条亮边。 */
    @JavascriptInterface
    public void setTheme(final boolean dark) {
        activity.runOnUiThread(new Runnable() {
            @Override
            public void run() {
                activity.applyChrome(dark);
            }
        });
    }
}
