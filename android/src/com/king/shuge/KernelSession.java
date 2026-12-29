package com.king.shuge;

import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileInputStream;

/** 读内核保存的登录会话（~/.config/zlib/session.json），给需要手动发请求的地方复用。 */
final class KernelSession {
    private KernelSession() {
    }

    static JSONObject load(Kernel kernel) {
        try {
            File file = kernel.sessionFile();
            if (!file.isFile() || file.length() < 10) return null;
            FileInputStream in = new FileInputStream(file);
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            byte[] buf = new byte[4096];
            int read;
            while ((read = in.read(buf)) > 0) out.write(buf, 0, read);
            in.close();
            String raw = new String(out.toByteArray(), "UTF-8");
            if (raw.startsWith("\ufeff")) raw = raw.substring(1);
            return new JSONObject(raw);
        } catch (Exception e) {
            return null;
        }
    }

    static boolean hasSession(Kernel kernel) {
        JSONObject data = load(kernel);
        if (data == null) return false;
        return data.optJSONObject("cookies") != null && data.optJSONObject("cookies").length() > 0;
    }

    static String cookieHeader(Kernel kernel) {
        JSONObject data = load(kernel);
        if (data == null) return "";
        JSONObject cookies = data.optJSONObject("cookies");
        if (cookies == null) return "";
        StringBuilder sb = new StringBuilder();
        java.util.Iterator<String> it = cookies.keys();
        while (it.hasNext()) {
            String key = it.next();
            String value = cookies.optString(key, "");
            if (key.isEmpty() || value.isEmpty()) continue;
            if (sb.length() > 0) sb.append("; ");
            sb.append(key).append('=').append(value);
        }
        return sb.toString();
    }
}
