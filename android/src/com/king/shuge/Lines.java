package com.king.shuge;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.InetSocketAddress;
import java.net.Proxy;
import java.net.URL;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.concurrent.Callable;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** 线路（镜像域名）：候选清单、可用性探测、排序。逻辑对齐 app/domains.py。 */
final class Lines {
    static final String PROBE_PATH = "/eapi/info/domains";
    static final String UA = "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
            + "(KHTML, like Gecko) Chrome/126.0.0.0 Mobile Safari/537.36";
    private static final Pattern HOST_RE =
            Pattern.compile("^[a-z0-9]([a-z0-9\\-.]*[a-z0-9])?$", Pattern.CASE_INSENSITIVE);

    static final String[] BUILTIN = {
            "https://zlib.bz",
            "https://z-library.sk",
            "https://1lib.sk",
            "https://article.sk",
            "https://articles.sk",
            "https://z-lib.gd",
            "https://z-lib.fm",
            "https://z-lib.io",
            "https://singlelogin.re",
    };

    private Lines() {
    }

    /** 用户输入 → 规范的 https://host；不合法返回空串。 */
    static String normalize(String raw) {
        String text = raw == null ? "" : raw.trim();
        if (text.isEmpty()) return "";
        text = text.split("\\s+")[0].replaceAll("^[\"'\u201c\u201d<>]+|[\"'\u201c\u201d<>]+$", "");
        if (!text.matches("(?i)^https?://.*")) text = "https://" + text;
        try {
            URL url = new URL(text);
            String host = url.getHost() == null ? "" : url.getHost().toLowerCase(Locale.ROOT);
            if (host.isEmpty() || !HOST_RE.matcher(host).matches()) return "";
            if (host.indexOf('.') < 0 && !host.equals("localhost")) return "";
            int port = url.getPort();
            String netloc = (port > 0 && port != 80 && port != 443) ? host + ":" + port : host;
            String scheme = url.getProtocol() == null ? "https" : url.getProtocol().toLowerCase(Locale.ROOT);
            return scheme + "://" + netloc;
        } catch (Exception e) {
            return "";
        }
    }

    static String hostOf(String domain) {
        return (domain == null ? "" : domain).replaceAll("(?i)^https?://", "").replaceAll("/+$", "");
    }

    static String explain(String message, int status) {
        String low = message == null ? "" : message.toLowerCase(Locale.ROOT);
        if (status > 0) {
            if (status == 401 || status == 403) return "被对方拒绝访问（HTTP " + status + "）";
            if (status == 404) return "该地址不是 Z-Library 接口（HTTP 404）";
            if (status >= 500) return "对方服务器出错（HTTP " + status + "）";
            return "HTTP " + status;
        }
        if (low.contains("timed out") || low.contains("timeout")) return "连接超时";
        if (low.contains("proxy")) return "代理连不上这条线路";
        if (low.contains("unable to resolve host") || low.contains("nodename")
                || low.contains("no address associated")) return "域名解析失败（DNS）";
        if (low.contains("certificate") || low.contains("ssl") || low.contains("trust anchor"))
            return "证书校验失败";
        if (low.contains("refused")) return "连接被拒绝";
        if (low.contains("reset") || low.contains("closed") || low.contains("broken pipe")) return "连接被重置";
        if (low.contains("unreachable")) return "网络不可达";
        String text = message == null ? "" : message.trim();
        return text.length() > 120 ? text.substring(0, 120) : text;
    }

    static Proxy proxyFor(String proxy) {
        String text = proxy == null ? "" : proxy.trim();
        if (text.isEmpty()) return Proxy.NO_PROXY;
        try {
            if (!text.matches("(?i)^https?://.*")) text = "http://" + text;
            URL url = new URL(text);
            int port = url.getPort() > 0 ? url.getPort() : 8080;
            return new Proxy(Proxy.Type.HTTP, new InetSocketAddress(url.getHost(), port));
        } catch (Exception e) {
            return Proxy.NO_PROXY;
        }
    }

    /** 探测一条线路：命中了公开接口就认为可用。永不抛异常。 */
    static JSONObject probe(String domain, String proxy, int timeoutSec) {
        JSONObject result = new JSONObject();
        String line = normalize(domain);
        if (line.isEmpty()) line = domain == null ? "" : domain.trim();
        long started = System.currentTimeMillis();
        try {
            result.put("domain", line);
            result.put("ok", false);
            result.put("ms", 0);
            result.put("http_status", 0);
            result.put("error", "");
            result.put("mirrors", new JSONArray());
        } catch (Exception ignored) {
        }
        if (line.isEmpty()) {
            set(result, "error", "地址格式不对");
            return result;
        }
        HttpURLConnection conn = null;
        int status = 0;
        try {
            URL url = new URL(line + PROBE_PATH);
            conn = (HttpURLConnection) url.openConnection(proxyFor(proxy));
            conn.setConnectTimeout(Math.min(timeoutSec, 8) * 1000);
            conn.setReadTimeout(Math.min(timeoutSec, 8) * 1000);
            conn.setRequestProperty("User-Agent", UA);
            conn.setRequestProperty("Accept", "application/json");
            conn.setInstanceFollowRedirects(true);
            status = conn.getResponseCode();
            String body;
            InputStream in = status >= 400 ? conn.getErrorStream() : conn.getInputStream();
            body = readAll(in);
            set(result, "http_status", status);
            JSONObject data = body.startsWith("{") ? new JSONObject(body) : null;
            if (data == null || !data.has("domains")) {
                set(result, "error", "返回内容不是 Z-Library 接口");
            } else {
                set(result, "ok", status == 200);
                JSONArray mirrors = new JSONArray();
                JSONArray list = data.optJSONArray("domains");
                LinkedHashSet<String> seen = new LinkedHashSet<>();
                if (list != null) {
                    for (int i = 0; i < list.length(); i++) {
                        Object item = list.opt(i);
                        String raw = item instanceof JSONObject
                                ? ((JSONObject) item).optString("domain", "")
                                : String.valueOf(item);
                        String mirror = normalize(raw);
                        if (!mirror.isEmpty() && !mirror.equals(line) && seen.add(mirror)) mirrors.put(mirror);
                    }
                }
                set(result, "mirrors", mirrors);
            }
        } catch (Exception e) {
            if (status >= 400) set(result, "http_status", status);
            set(result, "error", explain(e.getMessage(), status >= 400 ? status : 0));
        } finally {
            if (conn != null) conn.disconnect();
        }
        set(result, "ms", (int) (System.currentTimeMillis() - started));
        return result;
    }

    private static void set(JSONObject obj, String key, Object value) {
        try {
            obj.put(key, value);
        } catch (Exception ignored) {
        }
    }

    private static String readAll(InputStream in) throws Exception {
        if (in == null) return "";
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int total = 0;
        int read;
        while ((read = in.read(buf)) > 0 && total < 200000) {
            out.write(buf, 0, read);
            total += read;
        }
        in.close();
        return Kernel.decode(out.toByteArray());
    }

    /** 并发探测多條线路；可用的排前面、按耗时。 */
    static List<JSONObject> probeAll(List<String> domains, final String proxy, final int timeoutSec) {
        final List<String> unique = new ArrayList<>();
        for (String raw : domains) {
            String line = normalize(raw);
            if (!line.isEmpty() && !unique.contains(line)) unique.add(line);
        }
        List<JSONObject> results = new ArrayList<>();
        if (unique.isEmpty()) return results;
        ExecutorService pool = Executors.newFixedThreadPool(Math.min(8, unique.size()));
        try {
            List<Future<JSONObject>> futures = new ArrayList<>();
            for (final String line : unique) {
                futures.add(pool.submit(new Callable<JSONObject>() {
                    @Override
                    public JSONObject call() {
                        return probe(line, proxy, timeoutSec);
                    }
                }));
            }
            for (Future<JSONObject> future : futures) {
                try {
                    results.add(future.get());
                } catch (Exception ignored) {
                }
            }
        } finally {
            pool.shutdownNow();
        }
        Collections.sort(results, new java.util.Comparator<JSONObject>() {
            @Override
            public int compare(JSONObject a, JSONObject b) {
                boolean okA = a.optBoolean("ok");
                boolean okB = b.optBoolean("ok");
                if (okA != okB) return okA ? -1 : 1;
                int msA = okA ? a.optInt("ms") : 0;
                int msB = okB ? b.optInt("ms") : 0;
                if (msA != msB) return msA - msB;
                return a.optString("domain").compareTo(b.optString("domain"));
            }
        });
        return results;
    }

    static String bestOf(List<JSONObject> results) {
        for (JSONObject item : results) {
            if (item.optBoolean("ok")) return item.optString("domain");
        }
        return "";
    }

    /** 内置 + 用户添加 + 自动发现的全部候选。 */
    static List<String> candidates(Store store) {
        LinkedHashSet<String> out = new LinkedHashSet<>();
        Collections.addAll(out, BUILTIN);
        JSONArray custom = store.arr("custom_domains");
        for (int i = 0; i < custom.length(); i++) out.add(custom.optString(i));
        JSONArray discovered = store.arr("discovered_domains");
        for (int i = 0; i < discovered.length(); i++) out.add(discovered.optString(i));
        List<String> list = new ArrayList<>();
        for (String raw : out) {
            String line = normalize(raw);
            if (!line.isEmpty() && !list.contains(line)) list.add(line);
        }
        return list;
    }

    static String firstMatch(String text, String regex, int group) {
        Matcher matcher = Pattern.compile(regex).matcher(text == null ? "" : text);
        return matcher.find() ? matcher.group(group) : "";
    }
}
