/* 书阁 · 原生桥
 *
 * 页面跑在 WebView 里，没有服务器可访问。所有数据都通过 Java 注入的 window.Shuge 拿到：
 *   Shuge.request(id, path, method, body)  →  异步回调 window.__shugeCb(id, base64(json))
 * 这里把它包成 Promise，并按约定把 { error } 变成可 catch 的异常。
 */
(function () {
  "use strict";

  var native = window.Shuge || null;
  var seq = 0;
  var pending = Object.create(null);
  var TIMEOUT_MS = 120000;

  function decodeBase64(b64) {
    var bin = window.atob(b64 || "");
    var len = bin.length;
    var bytes = new Uint8Array(len);
    for (var i = 0; i < len; i++) bytes[i] = bin.charCodeAt(i);
    if (window.TextDecoder) {
      try { return new TextDecoder("utf-8").decode(bytes); } catch (e) { /* 退回手写解码 */ }
    }
    var out = "";
    for (var j = 0; j < len; j++) {
      var c = bytes[j];
      if (c < 128) out += String.fromCharCode(c);
      else if (c > 191 && c < 224) out += String.fromCharCode(((c & 31) << 6) | (bytes[++j] & 63));
      else out += String.fromCharCode(((c & 15) << 12) | ((bytes[++j] & 63) << 6) | (bytes[++j] & 63));
    }
    return out;
  }

  window.__shugeCb = function (id, payload) {
    var entry = pending[id];
    if (!entry) return;
    delete pending[id];
    clearTimeout(entry.timer);
    entry.resolve(decodeBase64(payload));
  };

  function ApiError(message, detail, kind) {
    this.name = "ApiError";
    this.message = message || "操作失败";
    this.detail = detail || "";
    this.kind = kind || "error";
  }
  ApiError.prototype = Object.create(Error.prototype);
  ApiError.prototype.constructor = ApiError;

  /** 发一次接口调用，返回 Promise<对象>；接口报错时 reject(ApiError)。 */
  function api(path, options) {
    options = options || {};
    if (!native || typeof native.request !== "function") {
      return Promise.reject(new ApiError("内置接口不可用，请重新打开应用", "", "error"));
    }
    var method = (options.method || "GET").toUpperCase();
    var body = "";
    if (options.body !== undefined && options.body !== null) {
      body = typeof options.body === "string" ? options.body : JSON.stringify(options.body);
    }
    return new Promise(function (resolve, reject) {
      var id = "q" + (++seq);
      pending[id] = {
        resolve: function (text) {
          var data;
          try {
            data = JSON.parse(text);
          } catch (e) {
            reject(new ApiError("返回数据无法解析", String(text || "").slice(0, 200), "error"));
            return;
          }
          if (data && typeof data.error === "string" && data.error) {
            reject(new ApiError(data.error, data.detail, data.kind));
          } else {
            resolve(data || {});
          }
        },
        reject: reject,
        timer: setTimeout(function () {
          if (!pending[id]) return;
          delete pending[id];
          reject(new ApiError("等待超时，请检查网络后重试", "", "network"));
        }, options.timeout || TIMEOUT_MS)
      };
      try {
        native.request(id, path, method, body);
      } catch (e) {
        delete pending[id];
        reject(new ApiError("本机接口调用失败", String(e), "error"));
      }
    });
  }

  function call(name, arg) {
    if (!native || typeof native[name] !== "function") return undefined;
    try { return native[name](arg); } catch (e) { return undefined; }
  }

  window.ShugeBridge = {
    api: api,
    available: !!(native && native.request),
    ensureStorage: function () { call("ensureStorage"); },
    openExternal: function (url) { call("openExternal", url); },
    setTheme: function (dark) { call("setTheme", !!dark); },
    platform: function () { return call("platform") || "web"; },
    version: function () { return call("version") || ""; }
  };
})();
