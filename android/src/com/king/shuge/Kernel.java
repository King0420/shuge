package com.king.shuge;

import android.content.Context;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.Charset;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * 内置内核（heartleo/zlib 交叉编译的 arm64 版本）的调用封装。
 *
 * 桌面版是 Python 直接 subprocess 调 zlib.exe；Android 上同一份 Go 源码
 * 编译成 android/arm64，打进 APK 的 jniLibs，运行时从 nativeLibraryDir
 * 取出（只有这个目录允许执行）。参数、环境变量、重试策略都跟桌面版保持一致。
 */
final class Kernel {
    /** 伪装成 .so 才会被 PackageManager 解压到可执行目录。 */
    static final String BIN_NAME = "libshugekernel.so";
    private static final Charset UTF8 = Charset.forName("UTF-8");
    private static final Charset GBK = Charset.forName("GB18030");

    private final File exe;
    private final File home;
    private final File tmp;

    private Kernel(File exe, File home, File tmp) {
        this.exe = exe;
        this.home = home;
        this.tmp = tmp;
    }

    File binary() {
        return exe;
    }

    static Kernel create(Context ctx) throws IOException {
        File lib = new File(ctx.getApplicationInfo().nativeLibraryDir, BIN_NAME);
        if (!lib.isFile()) {
            throw new IOException("安装包里缺少内置组件（" + lib.getAbsolutePath() + "）");
        }
        File home = new File(ctx.getFilesDir(), "home");
        File tmp = new File(ctx.getCacheDir(), "kernel");
        //noinspection ResultOfMethodCallIgnored
        home.mkdirs();
        //noinspection ResultOfMethodCallIgnored
        tmp.mkdirs();
        return new Kernel(lib, home, tmp);
    }

    File home() {
        return home;
    }

    /** 内核自己维护的登录会话文件。 */
    File sessionFile() {
        return new File(new File(new File(home, ".config"), "zlib"), "session.json");
    }

    static final class Result {
        final int code;
        final String out;
        final String err;

        Result(int code, String out, String err) {
            this.code = code;
            this.out = out;
            this.err = err;
        }

        String message() {
            String text = err == null ? "" : err.trim();
            if (text.isEmpty()) text = out == null ? "" : out.trim();
            return text;
        }
    }

    ProcessBuilder builder(List<String> args, String domain, String proxy) {
        List<String> cmd = new ArrayList<>();
        cmd.add(exe.getAbsolutePath());
        cmd.addAll(args);
        ProcessBuilder pb = new ProcessBuilder(cmd);
        pb.directory(home);
        Map<String, String> env = pb.environment();
        env.put("HOME", home.getAbsolutePath());
        env.put("TMPDIR", tmp.getAbsolutePath());
        env.put("NO_COLOR", "1");
        env.put("CLICOLOR", "0");
        env.put("TERM", "dumb");
        env.put("LANG", "C.UTF-8");
        if (env.get("ZLIB_DOWNLOAD_RETRIES") == null) {
            env.put("ZLIB_DOWNLOAD_RETRIES", "4");
        }
        if (domain != null && domain.length() > 0) {
            env.put("ZLIB_DOMAIN", domain);
        } else {
            env.remove("ZLIB_DOMAIN");
        }
        if (proxy != null && proxy.length() > 0) {
            env.put("ZLIB_PROXY", proxy);
        } else {
            env.remove("ZLIB_PROXY");
        }
        return pb;
    }

    /**
     * 跑一次并把输出收完。内核偶发「瞬间退出 + 完全没输出」（错误码 5），
     * 那是启动失败而不是业务错误，重试几次基本就过了 —— 桌面版同款策略。
     */
    Result run(List<String> args, String domain, String proxy, int timeoutSec) throws IOException {
        Result last = null;
        for (int attempt = 1; attempt <= 3; attempt++) {
            ProcessBuilder pb = builder(args, domain, proxy);
            pb.redirectErrorStream(false);
            pb.redirectInput(ProcessBuilder.Redirect.from(new File("/dev/null")));
            Process proc = pb.start();
            Drain outDrain = new Drain(proc.getInputStream());
            Drain errDrain = new Drain(proc.getErrorStream());
            outDrain.start();
            errDrain.start();
            int code;
            try {
                code = waitFor(proc, timeoutSec);
            } catch (InterruptedException e) {
                proc.destroy();
                throw new IOException("操作被中断");
            }
            String out = outDrain.text();
            String err = errDrain.text();
            last = new Result(code, out, err);
            if (code == 0) return last;
            if (code == 5 && err.trim().isEmpty() && attempt < 3) {
                try {
                    Thread.sleep(300L * attempt);
                } catch (InterruptedException ignored) {
                }
                continue;
            }
            return last;
        }
        return last == null ? new Result(1, "", "内核没有响应") : last;
    }

    private static int waitFor(Process proc, int timeoutSec) throws IOException, InterruptedException {
        long deadline = System.currentTimeMillis() + Math.max(5, timeoutSec) * 1000L;
        while (System.currentTimeMillis() < deadline) {
            try {
                return proc.exitValue();
            } catch (IllegalThreadStateException running) {
                Thread.sleep(50);
            }
        }
        proc.destroy();
        throw new IOException("内核响应超时（" + timeoutSec + " 秒）");
    }

    /** 需要逐步读进度时用：调用方自己消费两路流。 */
    Process start(List<String> args, String domain, String proxy) throws IOException {
        ProcessBuilder pb = builder(args, domain, proxy);
        pb.redirectInput(ProcessBuilder.Redirect.from(new File("/dev/null")));
        return pb.start();
    }

    private static final class Drain extends Thread {
        private final InputStream in;
        private final ByteArrayOutputStream buf = new ByteArrayOutputStream();

        Drain(InputStream in) {
            this.in = in;
            setDaemon(true);
        }

        @Override
        public void run() {
            byte[] chunk = new byte[8192];
            try {
                int read;
                while ((read = in.read(chunk)) > 0) {
                    synchronized (buf) {
                        buf.write(chunk, 0, read);
                    }
                }
            } catch (IOException ignored) {
            }
        }

        String text() {
            synchronized (buf) {
                return decode(buf.toByteArray());
            }
        }
    }

    static String decode(byte[] raw) {
        try {
            return new String(raw, UTF8);
        } catch (Exception ignored) {
        }
        try {
            return new String(raw, GBK);
        } catch (Exception ignored) {
        }
        return new String(raw, UTF8);
    }
}
