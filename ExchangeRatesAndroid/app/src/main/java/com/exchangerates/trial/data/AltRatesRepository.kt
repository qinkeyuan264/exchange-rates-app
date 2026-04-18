package com.exchangerates.trial.data

import org.json.JSONObject

/**
 * 俄罗斯网络下常见可用的“静态 JSON”汇率源（通常走 CDN/GitHub）。
 * 来源：fawazahmed0/currency-api 通过 jsdelivr CDN 分发。
 *
 * 形如：
 * https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/usd.json
 * 返回 {"date":"2026-04-17","usd":{"cny":7.1,"rub":90,...}}
 */
class AltRatesRepository(
    private val baseUrl: String =
        "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies",
) {
    fun fetchUsdRates(): UsdRatesSnapshot {
        val raw = ApiHttp.get("$baseUrl/usd.json")
        val jo = JSONObject(raw)
        val date = jo.optString("date", "-")
        val usd = jo.optJSONObject("usd") ?: throw RuntimeException("无 usd 字段")
        val keys = usd.keys()
        val out = LinkedHashMap<String, Double>()
        while (keys.hasNext()) {
            val k0 = keys.next()
            val k = k0.uppercase()
            val v = usd.optDouble(k0, 0.0)
            if (k.length == 3 && v > 0) out[k] = v
        }
        if (out.isEmpty()) throw RuntimeException("usd 汇率为空")
        return UsdRatesSnapshot(date = date, rates = out, source = "jsdelivr-currency-api")
    }

    fun crossFromUsd(base: String, quote: String, snap: UsdRatesSnapshot): Double? {
        val b = base.uppercase()
        val q = quote.uppercase()
        if (b == q) return 1.0
        val rb = snap.rates[b] ?: return null
        val rq = snap.rates[q] ?: return null
        if (rb <= 0 || rq <= 0) return null
        // 1 USD = rb base, 1 USD = rq quote  =>  1 base = rq/rb quote
        return rq / rb
    }
}

