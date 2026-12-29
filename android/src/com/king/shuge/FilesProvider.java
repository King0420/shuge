package com.king.shuge;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;

/**
 * 只读文件出口。Android 7 之后不许用 file:// 把文件交给别的应用，
 * 这里自己实现一个最小 ContentProvider（不依赖 androidx），
 * 用 content://com.king.shuge.files/f?path=... 打开下载好的书。
 */
public final class FilesProvider extends ContentProvider {
    static final String AUTHORITY = "com.king.shuge.files";

    static Uri uriFor(File file) {
        return new Uri.Builder()
                .scheme("content")
                .authority(AUTHORITY)
                .appendPath("f")
                .appendQueryParameter("path", file.getAbsolutePath())
                .build();
    }

    static String mimeOf(String name) {
        String lower = name == null ? "" : name.toLowerCase();
        if (lower.endsWith(".epub")) return "application/epub+zip";
        if (lower.endsWith(".pdf")) return "application/pdf";
        if (lower.endsWith(".mobi")) return "application/x-mobipocket-ebook";
        if (lower.endsWith(".azw3") || lower.endsWith(".azw")) return "application/vnd.amazon.ebook";
        if (lower.endsWith(".fb2")) return "application/x-fictionbook+xml";
        if (lower.endsWith(".txt")) return "text/plain";
        if (lower.endsWith(".djvu")) return "image/vnd.djvu";
        if (lower.endsWith(".rtf")) return "application/rtf";
        return "application/octet-stream";
    }

    @Override
    public boolean onCreate() {
        return true;
    }

    private File fileOf(Uri uri) {
        String path = uri.getQueryParameter("path");
        if (path == null || path.isEmpty()) return null;
        File file = new File(path);
        // 只放行下载目录与应用私有目录，避免变成任意文件读取
        String target = file.getAbsolutePath();
        try {
            java.util.List<String> allowed = new java.util.ArrayList<>();
            if (getContext() != null) {
                File external = getContext().getExternalFilesDir(null);
                if (external != null) allowed.add(external.getAbsolutePath());
                allowed.add(getContext().getFilesDir().getAbsolutePath());
                File books = new File(android.os.Environment.getExternalStoragePublicDirectory(
                        android.os.Environment.DIRECTORY_DOWNLOADS), ShugePaths.BOOKS_FOLDER);
                allowed.add(books.getAbsolutePath());
            }
            for (String root : allowed) {
                if (target.startsWith(root)) return file;
            }
        } catch (Exception ignored) {
        }
        return null;
    }

    @Override
    public ParcelFileDescriptor openFile(Uri uri, String mode) throws java.io.FileNotFoundException {
        File file = fileOf(uri);
        if (file == null || !file.isFile()) throw new java.io.FileNotFoundException(String.valueOf(uri));
        return ParcelFileDescriptor.open(file, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override
    public String getType(Uri uri) {
        File file = fileOf(uri);
        return file == null ? "application/octet-stream" : mimeOf(file.getName());
    }

    @Override
    public Cursor query(Uri uri, String[] projection, String selection, String[] selectionArgs, String sortOrder) {
        File file = fileOf(uri);
        if (file == null) return null;
        String[] columns = projection != null ? projection
                : new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE};
        MatrixCursor cursor = new MatrixCursor(columns, 1);
        Object[] row = new Object[columns.length];
        for (int i = 0; i < columns.length; i++) {
            if (OpenableColumns.DISPLAY_NAME.equals(columns[i])) row[i] = file.getName();
            else if (OpenableColumns.SIZE.equals(columns[i])) row[i] = file.length();
            else row[i] = null;
        }
        cursor.addRow(row);
        return cursor;
    }

    @Override
    public Uri insert(Uri uri, ContentValues values) {
        return null;
    }

    @Override
    public int delete(Uri uri, String selection, String[] selectionArgs) {
        return 0;
    }

    @Override
    public int update(Uri uri, ContentValues values, String selection, String[] selectionArgs) {
        return 0;
    }
}
