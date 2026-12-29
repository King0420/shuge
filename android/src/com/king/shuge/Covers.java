package com.king.shuge;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/**
 * 封面缓存：按「书」存（id 的 sha1），换线路/换镜像域名照样命中。
 *
 * 桌面版 1.0.4 把缓存从「按 URL」改成「按书」，这里沿用同一套规则；
 * 历史页的书目不封面字段，用 EAPI 详情接口回查一次再缓存。
 */
final class Covers {
    private static final int MAX_BYTES = 4 * 1024 * 1024;
    private static final int MAX_ENTRIES = 1200;
    private final File dir;
    private final File index;
    private JSONObject map;
    private final ExecutorService pool = Executors.newFixedThreadPool(4);

    Covers(Context ctx) {
        dir = new File(ctx.getFilesDir(), "covers");
        //noinspection ResultOfMethodCallIgnored
        dir.mkdirs();
        index = new File(ctx.getFilesDir(), "covers.json");
        map = new JSONObject();
        try {
            if (index.isFile()) {
                String raw = new String(readFile(index), "UTF-8");
                JSONObject saved = new JSONObject(raw);
                JSONObject items = saved.optJSONObject("items");
                if (items != null) map = items;
            }
        } catch (Exception ignored) {
        }
    }

    private static byte[] readFile(File file) throws Exception {
        FileInputStream in = new FileInputStream(file);
        try {
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[8192];
            int read;
            while ((read = in.read(buf)) > 0) out.write(buf, 0, read);
            return out.toByteArray();
        } finally {
            in.close();
        }
    }

    private static String sha1(String text) {
        try {
            MessageDigest md = MessageDigest.getInstance("SHA-1");
            byte[] digest = md.digest(text.getBytes("UTF-8"));
            StringBuilder sb = new StringBuilder();
            for (byte b : digest) sb.append(String.format("%02x", b));
            return sb.toString();
        } catch (Exception e) {
            return Integer.toHexString(text.hashCode());
        }
    }

    private File fileFor(String key) {
        return new File(dir, sha1(key) + ".img");
    }

    synchronized String cachedUrl(String key) {
        JSONObject item = map.optJSONObject(key);
        return item == null ? "" : item.optString("u", "");
    }

    synchronized void remember(String key, String url) {
        if (key == null || key.isEmpty() || url == null || url.isEmpty()) return;
        try {
            JSONObject item = new JSONObject();
            item.put("u", url);
            item.put("at", System.currentTimeMillis() / 1000);
            map.put(key, item);
            if (map.length() > MAX_ENTRIES) trim();
            JSONObject root = new JSONObject();
            root.put("items", map);
            FileOutputStream out = new FileOutputStream(index);
            try {
                out.write(root.toString().getBytes("UTF-8"));
            } finally {
                out.close();
            }
        } catch (Exception ignored) {
        }
    }

    private void trim() {
        // 太老的条目直接丢掉，别让索引文件无限长
        long cutoff = System.currentTimeMillis() / 1000 - 90L * 24 * 3600;
        List<String> drop = new ArrayList<>();
        java.util.Iterator<String> it = map.keys();
        while (it.hasNext()) {
            String key = it.next();
            JSONObject item = map.optJSONObject(key);
            if (item != null && item.optLong("at", 0) < cutoff) drop.add(key);
        }
        for (String key : drop) map.remove(key);
    }

    /** 命中直接返回文件；否则下载并存。调用方负责给 url。 */
    byte[] read(String key, String url, String referer, String proxy) {
        File file = fileFor(key);
        if (file.isFile() && file.length() > 512) {
            try {
                return readFile(file);
            } catch (Exception ignored) {
            }
        }
        if (url == null || url.isEmpty()) return null;
        byte[] data = download(url, referer, proxy);
        if (data != null && data.length > 512) {
            try {
                FileOutputStream out = new FileOutputStream(file);
                try {
                    out.write(data);
                } finally {
                    out.close();
                }
            } catch (Exception ignored) {
            }
            return data;
        }
        return null;
    }

    static byte[] download(String url, String referer, String proxy) {
        HttpURLConnection conn = null;
        try {
            URL target = new URL(url);
            conn = (HttpURLConnection) target.openConnection(Lines.proxyFor(proxy));
            conn.setConnectTimeout(8000);
            conn.setReadTimeout(12000);
            conn.setRequestProperty("User-Agent", Lines.UA);
            conn.setRequestProperty("Accept", "image/avif,image/webp,image/jpeg,image/png,*/*");
            if (referer != null && !referer.isEmpty()) {
                conn.setRequestProperty("Referer", referer.endsWith("/") ? referer : referer + "/");
            }
            conn.setInstanceFollowRedirects(true);
            int status = conn.getResponseCode();
            if (status / 100 != 2) return null;
            InputStream in = conn.getInputStream();
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[16384];
            int read;
            int total = 0;
            while ((read = in.read(buf)) > 0) {
                total += read;
                if (total > MAX_BYTES) break;
                out.write(buf, 0, read);
            }
            in.close();
            byte[] data = out.toByteArray();
            if (data.length < 512) return null;
            // 内核用这个占位图表示"没有封面"，别缓存成真封面
            if (data.length < 1024 && isPlaceholder(data)) return null;
            return data;
        } catch (Exception e) {
            return null;
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static boolean isPlaceholder(byte[] data) {
        Bitmap bmp = null;
        try {
            bmp = BitmapFactory.decodeByteArray(data, 0, data.length);
            return bmp == null;
        } catch (Exception e) {
            return true;
        } finally {
            if (bmp != null) bmp.recycle();
        }
    }

    /** 历史页：用会话 cookie 查一次书籍详情拿封面地址。 */
    String lookupHistoryCover(String bookId, String domain, String proxy, Kernel kernel) {
        String cached = cachedUrl("id:" + bookId);
        if (!cached.isEmpty()) return cached;
        String[] parts = bookId == null ? new String[0] : bookId.split(":");
        if (parts.length < 2 || parts[0].isEmpty() || parts[1].isEmpty()) return "";
        String cookie = KernelSession.cookieHeader(kernel);
        if (cookie.isEmpty()) return "";
        String base = (domain == null ? "" : domain).replaceAll("/+$", "");
        if (base.isEmpty()) return "";
        HttpURLConnection conn = null;
        try {
            URL url = new URL(base + "/eapi/book/" + parts[0] + "/" + parts[1]);
            conn = (HttpURLConnection) url.openConnection(Lines.proxyFor(proxy));
            conn.setConnectTimeout(8000);
            conn.setReadTimeout(8000);
            conn.setRequestProperty("User-Agent", Lines.UA);
            conn.setRequestProperty("Accept", "application/json");
            conn.setRequestProperty("Cookie", cookie);
            int status = conn.getResponseCode();
            if (status / 100 != 2) return "";
            byte[] raw = readAllLimited(conn.getInputStream(), 1 << 20);
            JSONObject data = new JSONObject(new String(raw, "UTF-8"));
            JSONObject book = data.optJSONObject("book");
            String cover = book == null ? "" : book.optString("cover", "");
            if (cover.isEmpty()) cover = data.optString("cover", "");
            if (cover.isEmpty() || cover.contains("cover-not-exists")) return "";
            if (cover.startsWith("/")) cover = base + cover;
            remember("id:" + bookId, cover);
            return cover;
        } catch (Exception e) {
            return "";
        } finally {
            if (conn != null) conn.disconnect();
        }
    }

    private static byte[] readAllLimited(InputStream in, int limit) throws Exception {
        ByteArrayOutputStream out = new ByteArrayOutputStream();
        byte[] buf = new byte[8192];
        int read;
        int total = 0;
        while ((read = in.read(buf)) > 0 && total < limit) {
            out.write(buf, 0, read);
            total += read;
        }
        in.close();
        return out.toByteArray();
    }

    /** 列表一出来就把封面悄悄抓到本地：WebView 要图时多数已经命中缓存。 */
    void prefetch(final List<JSONObject> books, final String domain, final String proxy) {
        for (final JSONObject book : books) {
            final String cover = book.optString("cover", "");
            final String id = book.optString("id", "");
            if (cover.isEmpty() || id.isEmpty()) continue;
            if (cover.startsWith("/demo/")) continue;
            pool.submit(new Runnable() {
                @Override
                public void run() {
                    String url = cover.startsWith("/") ? domain + cover : cover;
                    read("id:" + id, url, domain, proxy);
                }
            });
        }
    }

    /** 后台批量补历史封面，别阻塞列表。 */
    void prefetchHistory(List<JSONObject> books, final String domain, final String proxy, final Kernel kernel) {
        for (final JSONObject book : books) {
            if (!book.optString("cover").isEmpty()) continue;
            final String id = book.optString("id");
            if (id.isEmpty()) continue;
            pool.submit(new Runnable() {
                @Override
                public void run() {
                    String cover = lookupHistoryCover(id, domain, proxy, kernel);
                    if (!cover.isEmpty()) {
                        try {
                            book.put("cover", cover);
                        } catch (Exception ignored) {
                        }
                    }
                }
            });
        }
    }

    static void copy(InputStream in, OutputStream out) throws Exception {
        byte[] buf = new byte[8192];
        int read;
        while ((read = in.read(buf)) > 0) out.write(buf, 0, read);
    }
}
