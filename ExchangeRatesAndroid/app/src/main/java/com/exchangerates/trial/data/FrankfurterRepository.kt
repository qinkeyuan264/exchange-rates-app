package com.exchangerates.trial.data

import org.json.JSONArray
import org.json.JSONObject
import java.time.LocalDate
import java.time.format.DateTimeFormatter

/**
 * 与 Windows 版一致的 Frankfurter v2 调用。
 */
class FrankfurterRepository(
    private val baseUrls: List<String> = listOf(
        "https://api.frankfurter.dev/v2",
        // historical/alt domain that sometimes works when .dev is blocked
        "https://api.frankfurter.app",
        // some networks block *.dev; keep a plain domain fallback if present in future
        "https://api.frankfurter.app/v2",
    ),
) {
    private val dayFormat = DateTimeFormatter.ISO_LOCAL_DATE

    private fun throwIfApiMessage(jo: JSONObject) {
        val msg = jo.optString("message").takeIf { it.isNotBlank() }
            ?: jo.optString("error").takeIf { it.isNotBlank() }
        if (!msg.isNullOrBlank()) throw RuntimeException(msg)
    }

    fun fetchCurrencies(): List<CurrencyRow> {
        val raw = getFirstOk { base -> ApiHttp.get("${base.trimEnd('/')}/currencies") }
        val out = mutableListOf<CurrencyRow>()
        val t = raw.trim()
        when {
            t.startsWith("[") -> {
                val arr = JSONArray(raw)
                for (i in 0 until arr.length()) {
                    val o = arr.optJSONObject(i) ?: continue
                    val id = o.optString("id", o.optString("code", "")).uppercase()
                    val name = o.optString("name", o.optString("symbol", id))
                    if (id.length == 3) {
                        out += CurrencyRow(id, "$id — ${name.ifBlank { id }}")
                    }
                }
            }
            t.startsWith("{") -> {
                val jo = JSONObject(raw)
                throwIfApiMessage(jo)
                val keys = jo.keys()
                while (keys.hasNext()) {
                    val id = keys.next().uppercase()
                    val name = jo.optString(id, id)
                    if (id.length == 3) {
                        out += CurrencyRow(id, "$id — $name")
                    }
                }
            }
        }
        out.sortBy { it.code }
        return pinUsdRubCny(out)
    }

    private fun pinUsdRubCny(rows: List<CurrencyRow>): List<CurrencyRow> {
        val map = rows.associateBy { it.code }.toMutableMap()
        val order = listOf("USD", "RUB", "CNY")
        val head = order.mapNotNull { map.remove(it) }
        val tail = map.values.sortedBy { it.code }
        return head + tail
    }

    fun fetchRate(base: String, quote: String): RateSnapshot {
        val b = base.uppercase().trim()
        val q = quote.uppercase().trim()
        // Try multiple base URLs; try /rate first then /latest fallback.
        val raw = getFirstOk { base ->
            val b0 = base.trimEnd('/')
            runCatching { ApiHttp.get("$b0/rate/$b/$q") }.getOrElse { ApiHttp.get("$b0/latest?from=$b&to=$q") }
        }
        return parseRateJson(raw, b, q)
    }

    private fun parseRateJson(raw: String, b: String, q: String): RateSnapshot {
        val jo = JSONObject(raw)
        throwIfApiMessage(jo)
        val rate = jo.optDouble("rate", Double.NaN)
        if (!rate.isNaN()) {
            val d = jo.optString("date", jo.optString("as_of", "-"))
            return RateSnapshot(b, q, d, rate)
        }
        return parseLatestJson(raw, b, q)
    }

    private fun parseLatestJson(raw: String, b: String, q: String): RateSnapshot {
        val jo = JSONObject(raw)
        throwIfApiMessage(jo)
        val rates = jo.optJSONObject("rates")
        val rate = rates?.optDouble(q, Double.NaN) ?: Double.NaN
        if (rate.isNaN()) throw RuntimeException("无有效汇率")
        val d = jo.optString("date", "-")
        return RateSnapshot(b, q, d, rate)
    }

    fun fetchTimeSeries(
        base: String,
        quote: String,
        from: LocalDate,
        to: LocalDate,
        group: String? = null,
    ): List<Pair<String, Double>> {
        val b = base.uppercase().trim()
        val q = quote.uppercase().trim()
        val fromS = from.format(dayFormat)
        val toS = to.format(dayFormat)
        var qstr = "base=$b&quotes=$q&from=$fromS&to=$toS"
        if (!group.isNullOrBlank()) qstr += "&group=$group"
        val raw = getFirstOk { base -> ApiHttp.get("${base.trimEnd('/')}/rates?$qstr") }

        val out = mutableListOf<Pair<String, Double>>()
        when {
            raw.trim().startsWith("[") -> {
                val arr = JSONArray(raw)
                for (i in 0 until arr.length()) {
                    val o = arr.optJSONObject(i) ?: continue
                    val d = o.optString("date", "")
                    val r = o.optDouble("rate", Double.NaN)
                    if (d.isNotBlank() && !r.isNaN()) out += d to r
                }
            }
            else -> {
                val jo = JSONObject(raw)
                throwIfApiMessage(jo)
                val rates = jo.optJSONObject("rates")
                if (rates != null) {
                    val keys = rates.keys()
                    while (keys.hasNext()) {
                        val d = keys.next()
                        val dayObj = rates.optJSONObject(d) ?: continue
                        val r = dayObj.optDouble(q, Double.NaN)
                        if (!r.isNaN()) out += d to r
                    }
                }
            }
        }
        out.sortBy { it.first }
        return out
    }

    private inline fun getFirstOk(fetch: (String) -> String): String {
        var last: Exception? = null
        for (b in baseUrls) {
            try {
                return fetch(b)
            } catch (e: Exception) {
                last = e
            }
        }
        throw (last ?: RuntimeException("所有数据源均失败"))
    }
}
