package com.exchangerates.trial.data

import org.json.JSONObject

class OpenErRepository(
    private val url: String = "https://open.er-api.com/v6/latest/USD",
) {
    private fun okOrNull(jo: JSONObject): Boolean {
        val ok = jo.optString("result").equals("success", ignoreCase = true) ||
            jo.optBoolean("success", false)
        return ok
    }

    fun fetchRatesUsd(): Pair<Map<String, Double>, String>? {
        return try {
            val raw = ApiHttp.get(url)
            val jo = JSONObject(raw)
            if (!okOrNull(jo)) return null
            val rates = jo.optJSONObject("rates") ?: return null
            val keys = rates.keys()
            val out = LinkedHashMap<String, Double>()
            while (keys.hasNext()) {
                val k = keys.next().uppercase()
                val v = rates.optDouble(k, 0.0)
                if (k.length == 3 && v > 0) out[k] = v
            }
            val meta = jo.optString("time_last_update_utc", "")
            out to meta
        } catch (_: Exception) {
            null
        }
    }

    fun fetchCross(base: String, quote: String): Pair<Double, String>? {
        val b = base.uppercase().trim()
        val q = quote.uppercase().trim()
        if (b == q) return null
        return try {
            val raw = ApiHttp.get(url)
            val jo = JSONObject(raw)
            if (!okOrNull(jo)) return null
            val rates = jo.optJSONObject("rates") ?: return null
            val rb = rates.optDouble(b, 0.0)
            val rq = rates.optDouble(q, 0.0)
            if (rb <= 0 || rq <= 0) return null
            val rate = rq / rb
            val meta = jo.optString("time_last_update_utc", "")
            rate to meta
        } catch (_: Exception) {
            null
        }
    }
}
