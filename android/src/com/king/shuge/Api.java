package com.king.shuge;

import android.content.Context;
import android.content.Intent;
import android.net.Uri;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.File;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

/** 桌面版 app/server.py 的接口层搬到 Android：同样的路径、同样的 JSON 结构。 */
final class Api {
    static final String APP_NAME = "书阁";
    static final String APP_SUBTITLE = "Z-Library 客户端";
    static final String APP_VERSION = "1.0.5";

    static final String[] EXTENSIONS = {"epub", "pdf", "mobi", "azw3", "fb2", "txt", "djvu", "rtf"};
    static final String[][] LANGUAGES = {
            {"chinese", "中文"}, {"english", "英文"}, {"japanese", "日文"}, {"korean", "韩文"},
            {"french", "法文"}, {"german", "德文"}, {"spanish", "西班牙文"}, {"russian", "俄文"},
            {"italian", "意大利文"}, {"portuguese", "葡萄牙文"},
    };
    static final String[][] ORDERS = {
            {"popular", "最热门"}, {"bestmatch", "最匹配"}, {"date", "最新上传"},
            {"year", "出版年份"}, {"titleA", "书名 A→Z"}, {"filesize", "文件最大"},
    };

    static final class Fail extends Exception {
        final String detail;
        final String kind;

        Fail(String message, String detail, String kind) {
            super(message);
            this.detail = detail == null ? "" : detail;
            this.kind = kind == null ? "error" : kind;
        }

        Fail(String message) {
            this(message, "", "error");
        }
    }

    private final Context ctx;
    private final Store store;
    private final Kernel kernel;
    private final Jobs jobs;
    private final Covers covers;
    private JSONObject profileCache;
    private long profileAt;

    Api(Context ctx, Store store, Kernel kernel, Jobs jobs, Covers covers) {
        this.ctx = ctx;
        this.store = store;
        this.kernel = kernel;
        this.jobs = jobs;
        this.covers = covers;
    }

    // ---------------------------------------------------------------- helpers
    private static String queryParam(String path, String name) {
        int q = path.indexOf('?');
        if (q < 0) return "";
        String query = path.substring(q + 1);
        for (String pair : query.split("&")) {
            int eq = pair.indexOf('=');
            String key = eq < 0 ? pair : pair.substring(0, eq);
            if (!key.equals(name)) continue;
            String value = eq < 0 ? "" : pair.substring(eq + 1);
            try {
                return Uri.decode(value);
            } catch (Exception e) {
                return value;
            }
        }
        return "";
    }

    private static String pathOf(String path) {
        int q = path.indexOf('?');
        return q < 0 ? path : path.substring(0, q);
    }

    private static boolean bool(String value) {
        String low = value == null ? "" : value.trim().toLowerCase();
        return low.equals("1") || low.equals("true") || low.equals("yes") || low.equals("on");
    }

    private static int intOf(String value, int fallback) {
        try {
            return Integer.parseInt(value.trim());
        } catch (Exception e) {
            return fallback;
        }
    }

    private JSONObject jsonCall(List<String> args, String domain, String proxy, int timeout)
            throws Fail {
        Kernel.Result result;
        try {
            result = kernel.run(args, domain, proxy, timeout);
        } catch (Exception e) {
            throw new Fail("无法启动内置组件。", String.valueOf(e.getMessage()), "error");
        }
        String out = result.out == null ? "" : result.out.trim();
        if (result.code != 0) {
            String message = ZlibErrors.humanize(result.message(), result.code);
            throw new Fail(message, result.message(), ZlibErrors.kind(result.message()));
        }
        if (out.isEmpty()) {
            throw new Fail(ZlibErrors.humanize(result.message(), result.code), result.message(), "error");
        }
        int start = -1;
        for (int i = 0; i < out.length(); i++) {
            char c = out.charAt(i);
            if (c == '{' || c == '[') {
                start = i;
                break;
            }
        }
        if (start < 0) throw new Fail("返回数据无法解析。", out.substring(0, Math.min(400, out.length())), "error");
        String body = out.substring(start);
        try {
            if (body.startsWith("{")) return new JSONObject(body);
            JSONObject wrapper = new JSONObject();
            wrapper.put("items", new JSONArray(body));
            return wrapper;
        } catch (Exception e) {
            throw new Fail("返回数据无法解析。", body.substring(0, Math.min(400, body.length())), "error");
        }
    }

    static JSONObject normalizeBook(JSONObject raw) {
        JSONObject out = new JSONObject();
        if (raw == null) return out;
        try {
            String id = raw.optString("id", "");
            String hash = raw.optString("hash", "");
            if (!id.isEmpty() && !hash.isEmpty() && id.indexOf(':') < 0) id = id + ":" + hash;
            JSONArray authors = raw.optJSONArray("authors");
            if (authors == null) {
                authors = new JSONArray();
                String single = raw.optString("authors", "");
                if (!single.isEmpty()) authors.put(single);
            }
            out.put("id", id);
            out.put("url", raw.optString("url", ""));
            out.put("name", raw.optString("name", "").trim());
            out.put("authors", authors);
            out.put("publisher", raw.optString("publisher", ""));
            out.put("year", raw.optString("year", ""));
            out.put("language", raw.optString("language", ""));
            out.put("extension", raw.optString("extension", "").toLowerCase());
            out.put("size", raw.optString("size", ""));
            out.put("rating", raw.optString("rating", ""));
            out.put("quality", raw.optString("quality", ""));
            out.put("pages", raw.optString("pages", ""));
            out.put("isbn", raw.optString("isbn", raw.optString("isbn_13", "")));
            out.put("categories", raw.opt("categories") == null ? "" : String.valueOf(raw.opt("categories")));
            out.put("edition", raw.optString("edition", ""));
            out.put("description", raw.optString("description", ""));
            out.put("cover", raw.optString("cover", ""));
        } catch (Exception ignored) {
        }
        return out;
    }

    private static JSONObject normalizePage(JSONObject data) {
        JSONObject out = new JSONObject();
        JSONArray books = new JSONArray();
        JSONArray raw = data == null ? null : data.optJSONArray("books");
        if (raw == null && data != null) raw = data.optJSONArray("items");
        if (raw != null) {
            for (int i = 0; i < raw.length(); i++) {
                JSONObject item = raw.optJSONObject(i);
                if (item != null) books.put(normalizeBook(item));
            }
        }
        try {
            out.put("books", books);
            out.put("page", data == null ? 1 : data.optInt("page", 1));
            int total = data == null ? 1 : data.optInt("total_pages", data.optInt("totalPages", 1));
            out.put("total_pages", Math.max(1, total));
        } catch (Exception ignored) {
        }
        return out;
    }

    // ------------------------------------------------------------------ state
    JSONObject profile(boolean force) {
        long now = System.currentTimeMillis();
        if (!force && profileCache != null && now - profileAt < 60_000) return profileCache;
        JSONObject data;
        try {
            data = jsonCall(Arrays.asList("profile", "--json"), store.domain(), store.proxy(), 45);
        } catch (Fail fail) {
            data = null;
        }
        profileAt = now;
        profileCache = data;
        if (data != null && data.length() > 0) {
            store.put("last_profile", data);
            store.save();
        }
        return data;
    }

    JSONObject state(boolean force) {
        JSONObject profile = profile(force);
        boolean loggedIn = profile != null && profile.length() > 0;
        if (!loggedIn && KernelSession.hasSession(kernel)) {
            JSONObject last = store.obj("last_profile");
            if (last.length() > 0) {
                profile = last;
                loggedIn = true;
            }
        }
        JSONObject out = new JSONObject();
        try {
            JSONObject app = new JSONObject();
            app.put("name", APP_NAME);
            app.put("subtitle", APP_SUBTITLE);
            app.put("appVersion", APP_VERSION);
            app.put("version", "Android");
            out.put("app", app);
            out.put("loggedIn", loggedIn);
            out.put("profile", profile == null ? new JSONObject() : profile);
            out.put("weread", "");
            out.put("prefs", store.all());
            out.put("downloadDir", store.downloadDir());
            JSONObject options = new JSONObject();
            options.put("extensions", new JSONArray(Arrays.asList((Object[]) EXTENSIONS)));
            JSONArray langs = new JSONArray();
            for (String[] pair : LANGUAGES) langs.put(new JSONArray(Arrays.asList(pair[0], pair[1])));
            options.put("languages", langs);
            JSONArray orders = new JSONArray();
            for (String[] pair : ORDERS) orders.put(new JSONArray(Arrays.asList(pair[0], pair[1])));
            options.put("orders", orders);
            out.put("options", options);
            out.put("demo", false);
        } catch (Exception ignored) {
        }
        return out;
    }

    // ------------------------------------------------------------------ lines
    private void rememberTests(List<JSONObject> results) {
        JSONObject tests = store.obj("domain_tests");
        long now = System.currentTimeMillis() / 1000;
        try {
            for (JSONObject result : results) {
                String line = result.optString("domain");
                if (line.isEmpty()) continue;
                JSONObject item = new JSONObject();
                item.put("ok", result.optBoolean("ok"));
                item.put("ms", result.optInt("ms"));
                item.put("http_status", result.optInt("http_status"));
                item.put("error", result.optString("error"));
                item.put("at", now);
                tests.put(line, item);
            }
            if (tests.length() > 40) {
                JSONObject trimmed = new JSONObject();
                List<String> keys = new ArrayList<>();
                java.util.Iterator<String> it = tests.keys();
                while (it.hasNext()) keys.add(it.next());
                java.util.Collections.sort(keys, new java.util.Comparator<String>() {
                    @Override
                    public int compare(String a, String b) {
                        return Long.compare(0, 0);
                    }
                });
                int keep = 0;
                for (String key : keys) {
                    if (keep++ >= 40) break;
                    trimmed.put(key, tests.opt(key));
                }
                tests = trimmed;
            }
        } catch (Exception ignored) {
        }
        store.put("domain_tests", tests);
        store.save();
    }

    private JSONArray inventory() {
        JSONArray out = new JSONArray();
        JSONObject tests = store.obj("domain_tests");
        JSONArray custom = store.arr("custom_domains");
        JSONArray discovered = store.arr("discovered_domains");
        List<String> builtin = Arrays.asList(Lines.BUILTIN);
        List<String> all = Lines.candidates(store);
        String current = store.domain();
        for (String line : all) {
            JSONObject item = new JSONObject();
            try {
                String source = builtin.contains(line) ? "builtin"
                        : contains(custom, line) ? "custom" : "mirror";
                JSONObject test = tests.optJSONObject(line);
                boolean ok = test != null && test.optBoolean("ok");
                boolean tested = test != null;
                item.put("domain", line);
                item.put("host", Lines.hostOf(line));
                item.put("source", source);
                item.put("current", line.equals(current));
                item.put("status", !tested ? "unknown" : ok ? "ok" : "fail");
                item.put("ms", test == null ? 0 : test.optInt("ms"));
                item.put("http_status", test == null ? 0 : test.optInt("http_status"));
                item.put("error", test == null ? "" : test.optString("error"));
                item.put("tested", test == null ? 0 : test.optLong("at"));
            } catch (Exception ignored) {
            }
            out.put(item);
        }
        return out;
    }

    private static boolean contains(JSONArray arr, String value) {
        for (int i = 0; i < arr.length(); i++) {
            if (value.equals(Lines.normalize(arr.optString(i)))) return true;
        }
        return false;
    }

    JSONObject linesPayload() {
        JSONArray items = inventory();
        List<JSONObject> sorted = new ArrayList<>();
        for (int i = 0; i < items.length(); i++) {
            JSONObject item = items.optJSONObject(i);
            if (item != null) sorted.add(item);
        }
        java.util.Collections.sort(sorted, new java.util.Comparator<JSONObject>() {
            @Override
            public int compare(JSONObject a, JSONObject b) {
                String sa = a.optString("status");
                String sb = b.optString("status");
                int ra = sa.equals("ok") ? 0 : sa.equals("unknown") ? 1 : 2;
                int rb = sb.equals("ok") ? 0 : sb.equals("unknown") ? 1 : 2;
                if (ra != rb) return ra - rb;
                if (ra == 0) return a.optInt("ms") - b.optInt("ms");
                return a.optString("host").compareTo(b.optString("host"));
            }
        });
        JSONArray ordered = new JSONArray();
        int healthy = 0;
        String best = "";
        for (JSONObject item : sorted) {
            ordered.put(item);
            if ("ok".equals(item.optString("status"))) {
                healthy++;
                if (best.isEmpty()) best = item.optString("domain");
            }
        }
        JSONObject out = new JSONObject();
        try {
            out.put("current", store.domain());
            out.put("domains", ordered);
            out.put("healthy", healthy);
            out.put("best", best);
        } catch (Exception ignored) {
        }
        return out;
    }

    private JSONObject selectLine(String domain) throws Fail {
        String line = Lines.normalize(domain);
        if (line.isEmpty()) throw new Fail("线路地址格式不对。");
        String previous = store.domain();
        if (!line.equals(previous)) {
            store.put("domain", line);
            store.save();
            profileCache = null;
        }
        return linesPayload();
    }

    private JSONObject scanLines(String proxy) {
        List<JSONObject> results = Lines.probeAll(Lines.candidates(store), proxy, 6);
        rememberTests(results);
        JSONArray mirrors = new JSONArray();
        for (JSONObject result : results) {
            JSONArray found = result.optJSONArray("mirrors");
            if (found == null) continue;
            for (int i = 0; i < found.length(); i++) {
                String mirror = Lines.normalize(found.optString(i));
                if (!mirror.isEmpty() && !contains(mirrors, mirror)) mirrors.put(mirror);
            }
        }
        if (mirrors.length() > 0) {
            JSONArray discovered = store.arr("discovered_domains");
            for (int i = 0; i < mirrors.length(); i++) {
                String mirror = mirrors.optString(i);
                if (!contains(discovered, mirror)) discovered.put(mirror);
            }
            store.put("discovered_domains", discovered);
            store.save();
        }
        return linesPayload();
    }

    // ----------------------------------------------------------------- routes
    String handle(String path, String method, String bodyText) {
        String route = pathOf(path);
        JSONObject body = new JSONObject();
        if (bodyText != null && bodyText.trim().startsWith("{")) {
            try {
                body = new JSONObject(bodyText);
            } catch (Exception ignored) {
            }
        }
        try {
            return route(route, path, method, body).toString();
        } catch (Fail fail) {
            JSONObject error = new JSONObject();
            try {
                error.put("error", fail.getMessage());
                error.put("detail", fail.detail);
                error.put("kind", fail.kind);
            } catch (Exception ignored) {
            }
            return error.toString();
        } catch (Throwable other) {
            JSONObject error = new JSONObject();
            try {
                error.put("error", "内部错误，请重试。");
                error.put("detail", String.valueOf(other.getMessage()));
                error.put("kind", "error");
            } catch (Exception ignored) {
            }
            return error.toString();
        }
    }

    private JSONObject route(String route, String fullPath, String method, JSONObject body) throws Fail {
        if (route.equals("/api/state")) {
            return state(bool(queryParam(fullPath, "refresh")));
        }
        if (route.equals("/api/search")) {
            return search(fullPath);
        }
        if (route.equals("/api/feed")) {
            return feed(fullPath);
        }
        if (route.equals("/api/jobs")) {
            JSONObject out = new JSONObject();
            try {
                out.put("jobs", jobs.snapshot());
            } catch (Exception ignored) {
            }
            return out;
        }
        if (route.equals("/api/domains")) {
            return linesPayload();
        }
        if (route.equals("/api/cover-b64")) {
            return coverBase64(fullPath);
        }
        if (route.equals("/api/covers")) {
            return cachedCovers(queryParam(fullPath, "ids"));
        }
        if (route.startsWith("/api/domains/")) {
            return domainAction(route, body);
        }
        if (route.equals("/api/login")) {
            return login(body);
        }
        if (route.equals("/api/logout")) {
            try {
                kernel.run(Arrays.asList("logout"), store.domain(), store.proxy(), 40);
            } catch (Exception ignored) {
            }
            profileCache = null;
            store.put("last_profile", new JSONObject());
            store.save();
            JSONObject out = new JSONObject();
            put(out, "ok", true);
            return out;
        }
        if (route.equals("/api/settings")) {
            return settings(body);
        }
        if (route.equals("/api/download")) {
            return download(body);
        }
        if (route.equals("/api/jobs/cancel")) {
            jobs.cancel(body.optString("id", ""));
            JSONObject out = new JSONObject();
            put(out, "ok", true);
            return out;
        }
        if (route.equals("/api/jobs/clear")) {
            jobs.clearFinished();
            JSONObject out = new JSONObject();
            put(out, "ok", true);
            return out;
        }
        if (route.equals("/api/pick-folder")) {
            JSONObject out = new JSONObject();
            put(out, "path", store.downloadDir());
            return out;
        }
        if (route.equals("/api/open")) {
            openFile(body.optString("path", ""));
            JSONObject out = new JSONObject();
            put(out, "ok", true);
            return out;
        }
        if (route.equals("/api/open-url")) {
            String url = body.optString("url", "");
            if (!url.startsWith("http://") && !url.startsWith("https://")) throw new Fail("链接无效。");
            try {
                Intent intent = new Intent(Intent.ACTION_VIEW, Uri.parse(url));
                intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
                ctx.startActivity(intent);
            } catch (Exception e) {
                throw new Fail("没有可以打开这个链接的应用。");
            }
            JSONObject out = new JSONObject();
            put(out, "ok", true);
            return out;
        }
        if (route.equals("/api/quit")) {
            JSONObject out = new JSONObject();
            put(out, "ok", true);
            return out;
        }
        throw new Fail("接口不存在：", route, "error");
    }

    private JSONObject search(String fullPath) throws Fail {
        String query = queryParam(fullPath, "q").trim();
        if (query.isEmpty()) throw new Fail("请输入要搜索的书名、作者或 ISBN。");
        int page = Math.max(1, intOf(queryParam(fullPath, "page"), 1));
        int count = Math.max(1, Math.min(50, intOf(queryParam(fullPath, "count"), 30)));
        List<String> args = new ArrayList<>();
        args.add("search");
        args.add(query);
        args.add("--json");
        args.add("--page");
        args.add(String.valueOf(page));
        args.add("--count");
        args.add(String.valueOf(count));
        for (String ext : queryParam(fullPath, "ext").split(",")) {
            if (!ext.trim().isEmpty()) {
                args.add("--ext");
                args.add(ext.trim());
            }
        }
        for (String lang : queryParam(fullPath, "lang").split(",")) {
            if (!lang.trim().isEmpty()) {
                args.add("--language");
                args.add(lang.trim());
            }
        }
        int from = intOf(queryParam(fullPath, "from"), 0);
        int to = intOf(queryParam(fullPath, "to"), 0);
        if (from > 0) {
            args.add("--from-year");
            args.add(String.valueOf(from));
        }
        if (to > 0) {
            args.add("--to-year");
            args.add(String.valueOf(to));
        }
        String order = queryParam(fullPath, "order");
        if (!order.isEmpty()) {
            args.add("--order");
            args.add(order);
        }
        if (bool(queryParam(fullPath, "exact"))) args.add("--exact");
        JSONObject payload = normalizePage(jsonCall(args, store.domain(), store.proxy(), 90));
        covers.prefetch(toList(payload.optJSONArray("books")), store.domain(), store.proxy());
        return payload;
    }

    private JSONObject feed(String fullPath) throws Fail {
        String kind = queryParam(fullPath, "kind");
        if (kind.isEmpty()) kind = "favorites";
        int page = Math.max(1, intOf(queryParam(fullPath, "page"), 1));
        String domain = store.domain();
        String proxy = store.proxy();
        if (kind.equals("favorites")) {
            JSONObject data = normalizePage(jsonCall(
                    Arrays.asList("favorites", "--json", "--page", String.valueOf(page)), domain, proxy, 60));
            covers.prefetch(toList(data.optJSONArray("books")), domain, proxy);
            return data;
        }
        if (kind.equals("history")) {
            JSONObject data = jsonCall(Arrays.asList("history", "--json", "--page", String.valueOf(page)),
                    domain, proxy, 60);
            JSONArray items = data.optJSONArray("items");
            JSONArray books = new JSONArray();
            List<JSONObject> plain = new ArrayList<>();
            if (items != null) {
                for (int i = 0; i < items.length(); i++) {
                    JSONObject item = items.optJSONObject(i);
                    if (item == null) continue;
                    JSONObject book = new JSONObject();
                    String id = item.optString("id", "");
                    String hash = item.optString("hash", "");
                    if (!id.isEmpty() && !hash.isEmpty()) id = id + ":" + hash;
                    try {
                        book.put("id", id);
                        book.put("url", item.optString("url", ""));
                        book.put("name", item.optString("name", ""));
                        book.put("authors", item.optJSONArray("authors") != null
                                ? item.optJSONArray("authors") : new JSONArray());
                        String date = item.optString("date", "");
                        book.put("year", date.length() >= 4 ? date.substring(0, 4) : "");
                        book.put("extension", item.optString("extension", ""));
                        book.put("size", item.optString("size", ""));
                        book.put("date", date);
                        book.put("cover", covers.cachedUrl("id:" + id));
                    } catch (Exception ignored) {
                    }
                    books.put(book);
                    plain.add(book);
                }
            }
            covers.prefetchHistory(plain, domain, proxy, kernel);
            JSONObject out = new JSONObject();
            try {
                out.put("books", books);
                out.put("page", data.optInt("page", 1));
                out.put("total_pages", Math.max(1, data.optInt("total_pages", 1)));
            } catch (Exception ignored) {
            }
            return out;
        }
        if (kind.equals("recommended") || kind.equals("popular")) {
            String command = kind.equals("recommended") ? "recommended" : "most-popular";
            JSONObject data = normalizePage(jsonCall(
                    Arrays.asList(command, "--json"), domain, proxy, 60));
            covers.prefetch(toList(data.optJSONArray("books")), domain, proxy);
            return data;
        }
        throw new Fail("未知的列表类型。");
    }

    /** 图片兜底：WebView 没拦住 file:// 请求时，前端用这个接口把图取回去当 data URI。 */
    private JSONObject coverBase64(String fullPath) {
        JSONObject out = new JSONObject();
        String url = queryParam(fullPath, "u");
        String ref = queryParam(fullPath, "ref");
        if (ref.isEmpty()) ref = queryParam(fullPath, "id");
        if (url.startsWith("/")) url = store.domain() + url;
        byte[] data = covers.read("id:" + ref, url, store.domain(), store.proxy());
        String encoded = "";
        if (data != null && data.length > 0) {
            encoded = android.util.Base64.encodeToString(data, android.util.Base64.NO_WRAP);
        }
        put(out, "data", encoded);
        return out;
    }

    private JSONObject cachedCovers(String ids) {
        JSONObject out = new JSONObject();
        JSONObject coversJson = new JSONObject();
        if (ids != null) {
            for (String id : ids.split(",")) {
                String key = id.trim();
                if (key.isEmpty()) continue;
                String url = covers.cachedUrl("id:" + key);
                if (!url.isEmpty()) {
                    try {
                        coversJson.put(key, url);
                    } catch (Exception ignored) {
                    }
                }
            }
        }
        put(out, "covers", coversJson);
        return out;
    }

    private JSONObject domainAction(String route, JSONObject body) throws Fail {
        if (route.equals("/api/domains/scan")) {
            return scanLines(body.optString("proxy", "").trim());
        }
        if (route.equals("/api/domains/test")) {
            JSONObject result = Lines.probe(body.optString("domain", ""), store.proxy(), 6);
            List<JSONObject> one = new ArrayList<>();
            one.add(result);
            rememberTests(one);
            JSONObject out = linesPayload();
            put(out, "result", result);
            return out;
        }
        if (route.equals("/api/domains/select")) {
            return selectLine(body.optString("domain", ""));
        }
        if (route.equals("/api/domains/auto")) {
            JSONObject payload = scanLines(body.optString("proxy", "").trim());
            String best = payload.optString("best", "");
            if (!best.isEmpty()) payload = selectLine(best);
            return payload;
        }
        if (route.equals("/api/domains/add")) {
            String line = Lines.normalize(body.optString("domain", ""));
            if (line.isEmpty()) throw new Fail("线路地址格式不对，请填完整地址，例如 https://zlib.bz");
            if (!contains(store.arr("custom_domains"), line)) {
                JSONArray custom = store.arr("custom_domains");
                custom.put(line);
                store.put("custom_domains", custom);
                store.save();
            }
            JSONObject result = Lines.probe(line, store.proxy(), 6);
            List<JSONObject> one = new ArrayList<>();
            one.add(result);
            rememberTests(one);
            JSONObject out = linesPayload();
            put(out, "result", result);
            return out;
        }
        if (route.equals("/api/domains/remove")) {
            String line = Lines.normalize(body.optString("domain", ""));
            JSONArray custom = new JSONArray();
            JSONArray old = store.arr("custom_domains");
            for (int i = 0; i < old.length(); i++) {
                if (!line.equals(Lines.normalize(old.optString(i)))) custom.put(old.optString(i));
            }
            JSONArray discovered = new JSONArray();
            JSONArray oldDiscovered = store.arr("discovered_domains");
            for (int i = 0; i < oldDiscovered.length(); i++) {
                if (!line.equals(Lines.normalize(oldDiscovered.optString(i)))) discovered.put(oldDiscovered.optString(i));
            }
            store.put("custom_domains", custom);
            store.put("discovered_domains", discovered);
            if (store.domain().equals(line)) {
                JSONObject payload = linesPayload();
                String best = payload.optString("best", "");
                store.put("domain", best);
                store.save();
                profileCache = null;
            }
            return linesPayload();
        }
        throw new Fail("接口不存在：", route, "error");
    }

    private JSONObject login(JSONObject body) throws Fail {
        String domain = Lines.normalize(body.optString("domain", ""));
        String email = body.optString("email", "").trim();
        String password = body.optString("password", "");
        if (domain.isEmpty() || email.isEmpty() || password.isEmpty()) {
            throw new Fail("请填写线路、邮箱和密码。");
        }
        List<String> args = Arrays.asList("login", "--domain", domain, "--email", email, "--password", password);
        Kernel.Result result;
        try {
            result = kernel.run(args, domain, store.proxy(), 100);
        } catch (Exception e) {
            throw new Fail("登录组件启动失败。", String.valueOf(e.getMessage()), "error");
        }
        if (result.code != 0) {
            String text = result.message();
            throw new Fail(ZlibErrors.humanize(text, result.code), text, ZlibErrors.kind(text));
        }
        store.put("domain", domain);
        store.put("onboarded", true);
        store.save();
        profileCache = null;
        JSONObject out = new JSONObject();
        put(out, "ok", true);
        put(out, "state", state(true));
        return out;
    }

    private JSONObject settings(JSONObject body) throws Fail {
        JSONObject patch = body.optJSONObject("patch");
        JSONObject clean = new JSONObject();
        if (patch != null) {
            try {
                if (patch.has("domain")) clean.put("domain", Lines.normalize(patch.optString("domain")));
                if (patch.has("proxy")) clean.put("proxy", patch.optString("proxy", "").trim());
                if (patch.has("download_dir")) clean.put("download_dir", patch.optString("download_dir", "").trim());
                if (patch.has("order")) clean.put("order", patch.optString("order", "popular"));
                if (patch.has("page_size")) clean.put("page_size", Math.max(10, Math.min(50, patch.optInt("page_size", 30))));
                if (patch.has("weread")) clean.put("weread", patch.optBoolean("weread"));
                if (patch.has("ext")) clean.put("ext", patch.optJSONArray("ext") == null ? new JSONArray() : patch.optJSONArray("ext"));
                if (patch.has("lang")) clean.put("lang", patch.optJSONArray("lang") == null ? new JSONArray() : patch.optJSONArray("lang"));
                if (patch.has("onboarded")) clean.put("onboarded", patch.optBoolean("onboarded"));
            } catch (Exception ignored) {
            }
        }
        store.patch(clean);
        store.save();
        profileCache = null;
        JSONObject out = new JSONObject();
        put(out, "ok", true);
        put(out, "state", state(false));
        return out;
    }

    private JSONObject download(JSONObject body) throws Fail {
        JSONObject book = body.optJSONObject("book");
        if (book == null || book.optString("id", "").isEmpty()) {
            throw new Fail("这本书缺少下载编号，请刷新列表后重试。");
        }
        String dir = body.optString("dir", "").trim();
        if (dir.isEmpty()) dir = store.downloadDir();
        if (!ShugePaths.canWritePublic() && !new File(dir).canWrite()) {
            // 没授权就退到应用自己的目录，别让下载白跑一趟
            File fallback = ShugePaths.fallbackBooksDir();
            if (fallback != null) dir = fallback.getAbsolutePath();
        }
        JSONObject out = new JSONObject();
        put(out, "job", jobs.add(book, dir).toJson());
        return out;
    }

    private void openFile(String path) throws Fail {
        File file = new File(path);
        if (!file.isFile()) throw new Fail("找不到这个文件，可能已被移动或删除。");
        Uri uri = FilesProvider.uriFor(file);
        Intent intent = new Intent(Intent.ACTION_VIEW);
        intent.setDataAndType(uri, FilesProvider.mimeOf(file.getName()));
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {
            ctx.startActivity(intent);
        } catch (Exception e) {
            throw new Fail("没有能打开这种格式的应用，可以去文件管理器里打开。");
        }
    }

    private static List<JSONObject> toList(JSONArray array) {
        List<JSONObject> out = new ArrayList<>();
        if (array == null) return out;
        for (int i = 0; i < array.length(); i++) {
            JSONObject item = array.optJSONObject(i);
            if (item != null) out.add(item);
        }
        return out;
    }

    private static void put(JSONObject obj, String key, Object value) {
        try {
            obj.put(key, value);
        } catch (Exception ignored) {
        }
    }
}
