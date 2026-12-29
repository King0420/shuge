package com.king.shuge;

import org.json.JSONArray;
import org.json.JSONObject;

import java.io.BufferedReader;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.io.InputStreamReader;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Locale;
import java.util.UUID;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * 下载队列。桌面版 1.0 之后有一个「直连下载器」负责字节级进度，
 * 手机端先用内核的 download 命令（它自己会打 "42% (4.2 MB / 10.0 MB)"），
 * 进度按行解析，够用且少一层出错的地方。
 */
final class Jobs {
    private static final Pattern PROGRESS =
            Pattern.compile("(\\d{1,3})%\\s*\\(([\\d.]+)\\s*MB\\s*/\\s*([\\d.]+)\\s*MB\\)");
    private static final Pattern BYTES = Pattern.compile("^([\\d.]+)\\s*MB$");
    private static final Pattern ANSI = Pattern.compile("\u001b\\[[0-9;]*m");

    static final class Job {
        String id = UUID.randomUUID().toString().substring(0, 8);
        String bookId = "";
        String title = "";
        JSONArray authors = new JSONArray();
        String cover = "";
        String extension = "";
        String size = "";
        String status = "running";
        Double percent = 0.0;
        String mbDone = "0";
        String mbTotal = "";
        String path = "";
        String error = "";
        String note = "正在获取下载链接";
        long created = System.currentTimeMillis() / 1000;
        Long finished;
        Process proc;
        boolean canceled;

        JSONObject toJson() {
            JSONObject out = new JSONObject();
            try {
                out.put("id", id);
                out.put("book_id", bookId);
                out.put("title", title);
                out.put("authors", authors);
                out.put("cover", cover);
                out.put("extension", extension);
                out.put("size", size);
                out.put("status", status);
                out.put("percent", percent == null ? JSONObject.NULL : percent);
                out.put("mb_done", mbDone);
                out.put("mb_total", mbTotal);
                out.put("path", path);
                out.put("error", error);
                out.put("detail", "");
                out.put("note", note);
                out.put("created", created);
                out.put("finished", finished == null ? JSONObject.NULL : finished);
            } catch (Exception ignored) {
            }
            return out;
        }
    }

    private final List<Job> jobs = Collections.synchronizedList(new ArrayList<Job>());
    private final ExecutorService pool = Executors.newFixedThreadPool(2);
    private final Kernel kernel;
    private final Store store;
    private final File tmpRoot;

    private static final int HISTORY_LIMIT = 60;

    Jobs(Kernel kernel, Store store, File cacheDir) {
        this.kernel = kernel;
        this.store = store;
        this.tmpRoot = new File(cacheDir, "downloads");
        //noinspection ResultOfMethodCallIgnored
        tmpRoot.mkdirs();
        loadHistory();
    }

    /** 上次打开应用时下完的书：文件还在就列进下载页，重启后不至于一片空白。 */
    private void loadHistory() {
        JSONArray saved = store.arr("download_history");
        List<Job> restored = new ArrayList<>();
        for (int i = 0; i < saved.length(); i++) {
            JSONObject o = saved.optJSONObject(i);
            if (o == null) continue;
            String path = o.optString("path", "");
            if (path.isEmpty() || !new File(path).isFile()) continue;
            Job job = new Job();
            String id = o.optString("id", "");
            if (!id.isEmpty()) job.id = id;
            job.bookId = o.optString("book_id", "");
            job.title = o.optString("title", "");
            job.authors = o.optJSONArray("authors") != null ? o.optJSONArray("authors") : new JSONArray();
            job.cover = o.optString("cover", "");
            job.extension = o.optString("extension", "");
            job.size = o.optString("size", "");
            job.path = path;
            job.status = "done";
            job.percent = 100.0;
            job.note = "已完成";
            job.created = o.optLong("created", 0);
            job.finished = o.optLong("finished", 0);
            restored.add(job);
        }
        jobs.addAll(restored);
    }

    /** 只持久化已完成的记录；运行中的任务重启后本来就没法续传。 */
    private void saveHistory() {
        JSONArray out = new JSONArray();
        synchronized (jobs) {
            for (Job job : jobs) {
                if ("done".equals(job.status)) out.put(job.toJson());
            }
        }
        JSONArray trimmed = new JSONArray();
        int start = Math.max(0, out.length() - HISTORY_LIMIT);
        for (int i = start; i < out.length(); i++) trimmed.put(out.opt(i));
        store.put("download_history", trimmed);
        store.save();
    }

    JSONArray snapshot() {
        JSONArray out = new JSONArray();
        synchronized (jobs) {
            for (Job job : jobs) out.put(job.toJson());
        }
        return out;
    }

    Job add(JSONObject book, String directory) {
        final Job job = new Job();
        job.bookId = book.optString("id", "");
        job.title = book.optString("name", "");
        job.authors = book.optJSONArray("authors") != null ? book.optJSONArray("authors") : new JSONArray();
        job.cover = book.optString("cover", "");
        job.extension = book.optString("extension", "");
        job.size = book.optString("size", "");
        jobs.add(job);
        final File target = new File(directory == null || directory.trim().isEmpty()
                ? store.downloadDir() : directory.trim());
        pool.submit(new Runnable() {
            @Override
            public void run() {
                execute(job, target);
            }
        });
        return job;
    }

    private void execute(Job job, File targetDir) {
        File work = new File(tmpRoot, job.id);
        //noinspection ResultOfMethodCallIgnored
        work.mkdirs();
        try {
            List<String> args = new ArrayList<>();
            args.add("download");
            args.add(job.bookId);
            args.add("--json");
            args.add("--dir");
            args.add(work.getAbsolutePath());
            job.proc = kernel.start(args, store.domain(), store.proxy());
            BufferedReader reader = new BufferedReader(
                    new InputStreamReader(job.proc.getErrorStream(), "UTF-8"));
            StringBuilder tail = new StringBuilder();
            String line;
            while ((line = reader.readLine()) != null) {
                line = ANSI.matcher(line).replaceAll("").trim();
                if (line.isEmpty()) continue;
                Matcher match = PROGRESS.matcher(line);
                if (match.find()) {
                    job.percent = Math.min(100.0, Double.parseDouble(match.group(1)));
                    job.mbDone = match.group(2);
                    job.mbTotal = match.group(3);
                    if (job.note.startsWith("正在")) job.note = "下载中";
                    continue;
                }
                Matcher single = BYTES.matcher(line);
                if (single.find()) {
                    job.mbDone = single.group(1);
                    job.percent = null;
                    continue;
                }
                if (line.startsWith("Downloading:")) {
                    job.note = "正在获取下载链接";
                } else if (line.startsWith("Warning")) {
                    job.note = line;
                } else {
                    tail.append(line).append('\n');
                    if (tail.length() > 4000) tail.delete(0, tail.length() - 4000);
                }
            }
            int code = job.proc.waitFor();
            drainQuietly(job.proc.getInputStream());
            if (job.canceled) {
                job.status = "canceled";
                job.note = "已取消";
                job.finished = System.currentTimeMillis() / 1000;
                deleteTree(work);
                return;
            }
            if (code != 0) {
                job.status = "failed";
                job.error = ZlibErrors.humanize(tail.toString(), code);
                job.finished = System.currentTimeMillis() / 1000;
                deleteTree(work);
                return;
            }
            File produced = newestFile(work);
            if (produced == null) {
                job.status = "failed";
                job.error = "下载完成但没找到文件。";
                job.finished = System.currentTimeMillis() / 1000;
                return;
            }
            //noinspection ResultOfMethodCallIgnored
            targetDir.mkdirs();
            File finalPath = unique(new File(targetDir, produced.getName()));
            if (!move(produced, finalPath)) {
                job.status = "failed";
                job.error = "文件已下载，但移动到「" + targetDir.getName() + "」失败。";
                job.finished = System.currentTimeMillis() / 1000;
                return;
            }
            job.path = finalPath.getAbsolutePath();
            job.percent = 100.0;
            job.status = "done";
            job.note = "已完成";
            job.finished = System.currentTimeMillis() / 1000;
            deleteTree(work);
            saveHistory();
        } catch (Exception e) {
            if (job.canceled) {
                job.status = "canceled";
                job.finished = System.currentTimeMillis() / 1000;
                return;
            }
            job.status = "failed";
            job.error = "下载失败：" + (e.getMessage() == null ? e.toString() : e.getMessage());
            job.finished = System.currentTimeMillis() / 1000;
            deleteTree(work);
        }
    }

    private static void drainQuietly(InputStream in) {
        try {
            byte[] buf = new byte[4096];
            while (in.read(buf) > 0) {
                // 丢掉
            }
        } catch (Exception ignored) {
        }
    }

    private static File newestFile(File dir) {
        File best = null;
        File[] files = dir.listFiles();
        if (files == null) return null;
        for (File file : files) {
            if (file.isDirectory()) {
                File nested = newestFile(file);
                if (nested != null && (best == null || nested.lastModified() > best.lastModified())) best = nested;
                continue;
            }
            if (file.getName().startsWith(".")) continue;
            if (best == null || file.lastModified() > best.lastModified()) best = file;
        }
        return best;
    }

    private static File unique(File target) {
        if (!target.exists()) return target;
        String name = target.getName();
        String base = name;
        String ext = "";
        int dot = name.lastIndexOf('.');
        if (dot > 0) {
            base = name.substring(0, dot);
            ext = name.substring(dot);
        }
        for (int i = 2; i < 1000; i++) {
            File candidate = new File(target.getParentFile(), base + " (" + i + ")" + ext);
            if (!candidate.exists()) return candidate;
        }
        return target;
    }

    private static boolean move(File from, File to) {
        if (from.renameTo(to)) return true;
        FileInputStream in = null;
        FileOutputStream out = null;
        try {
            in = new FileInputStream(from);
            out = new FileOutputStream(to);
            Covers.copy(in, out);
            //noinspection ResultOfMethodCallIgnored
            from.delete();
            return true;
        } catch (Exception e) {
            //noinspection ResultOfMethodCallIgnored
            if (to.exists()) to.delete();
            return false;
        } finally {
            try {
                if (in != null) in.close();
            } catch (Exception ignored) {
            }
            try {
                if (out != null) out.close();
            } catch (Exception ignored) {
            }
        }
    }

    static void deleteTree(File file) {
        if (file == null || !file.exists()) return;
        File[] children = file.listFiles();
        if (children != null) {
            for (File child : children) deleteTree(child);
        }
        //noinspection ResultOfMethodCallIgnored
        file.delete();
    }

    void cancel(String id) {
        synchronized (jobs) {
            for (Job job : jobs) {
                if (job.id.equals(id)) {
                    job.canceled = true;
                    if (job.proc != null) job.proc.destroy();
                    return;
                }
            }
        }
    }

    void clearFinished() {
        synchronized (jobs) {
            List<Job> keep = new ArrayList<>();
            for (Job job : jobs) {
                if ("running".equals(job.status)) keep.add(job);
            }
            jobs.clear();
            jobs.addAll(keep);
        }
        saveHistory();
    }

    /** 文件大小 → 人类可读，队列里显示用。 */
    static String humanSize(long bytes) {
        if (bytes < 1024) return bytes + " B";
        double kb = bytes / 1024.0;
        if (kb < 1024) return String.format(Locale.US, "%.0f KB", kb);
        double mb = kb / 1024.0;
        if (mb < 1024) return String.format(Locale.US, "%.1f MB", mb);
        return String.format(Locale.US, "%.2f GB", mb / 1024.0);
    }
}
