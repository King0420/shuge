package com.king.shuge;

import java.util.Locale;

/** 把内核的英文报错翻成用户能照做的一句话（对齐 app/zlibcli.py 的 humanize）。 */
final class ZlibErrors {
    private ZlibErrors() {
    }

    static boolean isAuth(String text) {
        String low = lower(text);
        return low.contains("not logged in") || low.contains("no session") || low.contains("session expired")
                || low.contains("unauthorized") || low.contains("authorization failed")
                || low.contains("invalid credentials") || low.contains("login failed");
    }

    static boolean isNetwork(String text) {
        String low = lower(text);
        return low.contains("no domain") || low.contains("no such host") || low.contains("connection refused")
                || low.contains("connection reset") || low.contains("timeout") || low.contains("timed out")
                || low.contains("network is unreachable") || low.contains("tls") || low.contains("challenged")
                || low.contains("cloudflare") || low.contains("dial tcp");
    }

    static String kind(String text) {
        if (isAuth(text)) return "auth";
        if (isNetwork(text)) return "network";
        return "error";
    }

    private static String lower(String text) {
        return text == null ? "" : text.toLowerCase(Locale.ROOT);
    }

    static String humanize(String text, int code) {
        String low = lower(text);
        if (low.contains("incorrect email or password") || low.contains("invalid credentials")
                || low.contains("wrong password")) return "邮箱或密码不正确，请检查后重试。";
        if (low.contains("captcha") || low.contains("verification"))
            return "该线路要求人机验证，请换一条线路，或在电脑上用 cookies.txt 导入登录。";
        if (low.contains("login failed") || low.contains("authorization failed"))
            return "登录失败，请确认账号密码是否正确。";
        if (low.contains("not logged in") || low.contains("no session")) return "登录状态已失效，请重新登录。";
        if (low.contains("no domain") || low.contains("none of the known domains"))
            return "当前网络连不上任何线路，请换一条线路或打开代理。";
        if (low.contains("challenged") || low.contains("cloudflare")) return "该线路被人机验证拦截，请换一条线路。";
        if (low.contains("timeout") || low.contains("timed out")) return "连接超时，请检查网络后重试。";
        if (low.contains("permission denied") || low.contains("access is denied"))
            return "没有写入权限，请在设置里换一个下载文件夹。";
        if (low.contains("no space") || low.contains("disk full")) return "存储空间不足。";
        if (low.contains("quota") || low.contains("limit")) return "今日下载额度已用完，明天再试。";
        if (low.contains("book not found") || low.contains("no such book") || low.contains("invalid hash"))
            return "这本书在服务器上找不到了（可能已下架），刷新列表后换一本。";
        String first = "";
        String[] lines = (text == null ? "" : text).split("\n");
        for (String raw : lines) {
            String line = raw.trim();
            if (line.isEmpty()) continue;
            if (line.startsWith("Downloading:") || line.startsWith("Traceback") || line.startsWith("goroutine"))
                continue;
            if (line.startsWith("✗") || line.startsWith("Error") || line.startsWith("error:")
                    || line.startsWith("failed") || line.startsWith("Failed")) {
                first = line;
                break;
            }
            if (first.isEmpty()) first = line;
        }
        if (!first.isEmpty()) {
            first = first.replaceFirst("^[✗x×]\\s*(Error:\\s*)?", "");
            return "下载失败：" + (first.length() > 160 ? first.substring(0, 160) : first);
        }
        return code != 0 ? "操作失败（错误码 " + code + "）。" : "操作失败。";
    }
}
