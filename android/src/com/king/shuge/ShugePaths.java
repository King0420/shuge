package com.king.shuge;

import android.content.Context;
import android.os.Build;
import android.os.Environment;

import java.io.File;

/** 统一定位各类目录，别在业务代码里散落硬编码路径。 */
final class ShugePaths {
    static final String BOOKS_FOLDER = "书阁";

    private ShugePaths() {
    }

    /** 公共「下载/书阁」；写不进去（部分机型 / 没授权）就退到应用自己的外部目录。 */
    static String defaultBooksDir() {
        File publicDir = new File(
                Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS),
                BOOKS_FOLDER);
        try {
            if (publicDir.isDirectory() || publicDir.mkdirs()) {
                if (publicDir.canWrite()) return publicDir.getAbsolutePath();
            }
        } catch (SecurityException ignored) {
        }
        File fallback = fallbackBooksDir();
        return fallback == null ? publicDir.getAbsolutePath() : fallback.getAbsolutePath();
    }

    static File fallbackBooksDir() {
        Context ctx = ShugeApp.context();
        if (ctx == null) return null;
        File base = ctx.getExternalFilesDir(null);
        if (base == null) base = ctx.getFilesDir();
        File dir = new File(base, "Books");
        //noinspection ResultOfMethodCallIgnored
        dir.mkdirs();
        return dir;
    }

    /** 公共下载目录是否可写（Android 10 以下需要存储权限）。 */
    static boolean canWritePublic() {
        if (Build.VERSION.SDK_INT >= 29) {
            // targetSdk 28 + requestLegacyExternalStorage，29/30 仍然按旧模型走
            return Environment.getExternalStorageState().equals(Environment.MEDIA_MOUNTED);
        }
        try {
            File dir = Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS);
            if (!dir.isDirectory() && !dir.mkdirs()) return false;
            File probe = new File(dir, ".shuge-probe");
            if (probe.createNewFile()) {
                //noinspection ResultOfMethodCallIgnored
                probe.delete();
                return true;
            }
            return dir.canWrite();
        } catch (Exception e) {
            return false;
        }
    }
}
