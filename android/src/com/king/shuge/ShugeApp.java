package com.king.shuge;

import android.content.Context;

/** 存一份 ApplicationContext，给不方便层层传参的路径工具用。 */
final class ShugeApp {
    private static Context appContext;

    private ShugeApp() {
    }

    static void install(Context ctx) {
        appContext = ctx.getApplicationContext();
    }

    static Context context() {
        return appContext;
    }
}
