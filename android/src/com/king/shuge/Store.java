package com.king.shuge;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.util.ArrayList;
import java.util.List;

/**
 * 本机设置，字段与桌面版 app/prefs.py 的 DEFAULTS 一一对应，
 * 这样两边导出的配置可以互相看懂。
 */
final class Store {
    private static final String SP = "shuge.prefs";
    private final SharedPreferences sp;
    private JSONObject prefs;

    Store(Context ctx) {
        sp = ctx.getSharedPreferences(SP, Context.MODE_PRIVATE);
        prefs = defaults();
        String raw = sp.getString("json", "");
        if (raw != null && raw.length() > 2) {
            try {
                JSONObject saved = new JSONObject(raw);
                for (String key : keys(saved)) {
                    prefs.put(key, saved.get(key));
                }
            } catch (Exception ignored) {
            }
        }
    }

    private static List<String> keys(JSONObject obj) {
        List<String> out = new ArrayList<>();
        java.util.Iterator<String> it = obj.keys();
        while (it.hasNext()) out.add(it.next());
        return out;
    }

    static JSONObject defaults() {
        JSONObject p = new JSONObject();
        try {
            p.put("domain", "");
            p.put("proxy", "");
            p.put("download_dir", "");
            p.put("ext", new JSONArray());
            p.put("lang", new JSONArray());
            p.put("order", "popular");
            p.put("weread", false);
            p.put("page_size", 30);
            p.put("onboarded", false);
            p.put("custom_domains", new JSONArray());
            p.put("discovered_domains", new JSONArray());
            p.put("domain_tests", new JSONObject());
            p.put("last_autoswitch", new JSONObject());
            p.put("last_profile", new JSONObject());
        } catch (Exception ignored) {
        }
        return p;
    }

    synchronized JSONObject all() {
        try {
            return new JSONObject(prefs.toString());
        } catch (Exception e) {
            return defaults();
        }
    }

    synchronized String str(String key, String fallback) {
        String value = prefs.optString(key, fallback);
        return value == null ? fallback : value;
    }

    synchronized int num(String key, int fallback) {
        return prefs.optInt(key, fallback);
    }

    synchronized boolean flag(String key, boolean fallback) {
        return prefs.optBoolean(key, fallback);
    }

    synchronized JSONObject obj(String key) {
        JSONObject value = prefs.optJSONObject(key);
        return value == null ? new JSONObject() : value;
    }

    synchronized JSONArray arr(String key) {
        JSONArray value = prefs.optJSONArray(key);
        return value == null ? new JSONArray() : value;
    }

    synchronized void put(String key, Object value) {
        try {
            prefs.put(key, value);
        } catch (Exception ignored) {
        }
    }

    synchronized void patch(JSONObject clean) {
        if (clean == null) return;
        for (String key : keys(clean)) {
            try {
                prefs.put(key, clean.get(key));
            } catch (Exception ignored) {
            }
        }
    }

    synchronized void save() {
        sp.edit().putString("json", prefs.toString()).apply();
    }

    String domain() {
        return str("domain", "").trim();
    }

    String proxy() {
        return str("proxy", "").trim();
    }

    /** 下载目录：默认存到公共「下载/书阁」，用户改过就用改过的。 */
    String downloadDir() {
        String saved = str("download_dir", "").trim();
        if (saved.length() > 0) return saved;
        return ShugePaths.defaultBooksDir();
    }

    File downloadDirFile() {
        File dir = new File(downloadDir());
        if (!dir.isDirectory()) {
            //noinspection ResultOfMethodCallIgnored
            dir.mkdirs();
        }
        return dir;
    }
}
