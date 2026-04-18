package com.exchangerates.trial.domain

import com.exchangerates.trial.data.RssItem
import kotlin.math.pow

private val tonePos = listOf(
    "升值", "走强", "上涨", "升息", "鹰派", "hawkish", "rally", "surge", "gain",
    "strength", "stronger", "突破", "利好",
)
private val toneNeg = listOf(
    "贬值", "走弱", "下跌", "降息", "鸽派", "dovish", "slump", "plunge",
    "weakness", "weaker", "tumble", "跌破", "利空",
)

private val currencyZh: Map<String, String> = mapOf(
    "CNY" to "人民币",
    "CNH" to "离岸人民币",
    "USD" to "美元",
    "EUR" to "欧元",
    "GBP" to "英镑",
    "RUB" to "俄罗斯卢布",
    "JPY" to "日元",
    "HKD" to "港币",
)

fun termsForPair(base: String, quote: String): List<String> {
    val b = base.uppercase().trim()
    val q = quote.uppercase().trim()
    val out = LinkedHashSet<String>()
    listOf(b, q).forEach { code ->
        if (code.isNotBlank()) {
            out += code
            currencyZh[code]?.let { out += it }
            when (code) {
                "USD" -> listOf("dollar", "美元", "Fed", "美联储").forEach { out += it }
                "EUR" -> listOf("euro", "欧元", "ecb", "欧洲央行").forEach { out += it }
                "GBP" -> listOf("pound", "英镑", "boe").forEach { out += it }
                "JPY" -> listOf("yen", "日元", "boj").forEach { out += it }
                "CNY", "CNH" -> listOf("人民币", "yuan", "rmb", "在岸", "离岸", "中国央行").forEach { out += it }
                "RUB" -> listOf("卢布", "ruble", "俄国", "俄罗斯").forEach { out += it }
                "HKD" -> listOf("港币", "港元", "Hong Kong").forEach { out += it }
            }
        }
    }
    listOf("forex", "fx", "汇率", "foreign exchange", "currency").forEach { out += it }
    return out.toList()
}

fun relevanceScore(title: String, terms: List<String>): Int {
    val t = title.lowercase()
    var s = 0
    for (w in terms) {
        if (w.isNotBlank() && t.contains(w.lowercase())) s += 2
    }
    return s
}

fun pickRelated(entries: List<RssItem>, base: String, quote: String, limit: Int): Pair<List<RssItem>, Boolean> {
    val terms = termsForPair(base, quote)
    val scored = entries.map { relevanceScore(it.title, terms) to it }.sortedByDescending { it.first }
    val matched = scored.filter { it.first > 0 }.map { it.second }.take(limit)
    if (matched.isNotEmpty()) return matched to true
    return scored.map { it.second }.take(limit) to false
}

fun titleToneDelta(title: String): Int {
    val t = title.lowercase()
    val p = tonePos.count { t.contains(it.lowercase()) }
    val n = toneNeg.count { t.contains(it.lowercase()) }
    return when {
        p == 0 && n == 0 -> 0
        p > n -> 1
        n > p -> -1
        else -> 0
    }
}

data class ScenarioBand(val mid: Double, val low: Double, val high: Double, val deltaPct: Double)

fun heuristicScenarioBand(
    anchor: Double,
    pos: Int,
    neg: Int,
    neu: Int,
    horizonDays: Int,
): ScenarioBand? {
    if (anchor <= 0) return null
    val total = pos + neg + neu
    if (total <= 0) return null
    val balance = (pos - neg) / total.toDouble()
    val neuRatio = neu / total.toDouble()
    val damp = maxOf(0.22, 1.0 - 0.45 * neuRatio)
    val baseMove = balance * damp * 0.009
    val hScale = minOf(1.45, maxOf(0.88, (maxOf(1, horizonDays) / 30.0).pow(0.38)))
    var midPct = baseMove * hScale
    midPct = midPct.coerceIn(-0.012, 0.012)
    val mid = anchor * (1.0 + midPct)
    var halfSpread = minOf(0.007, (0.0038 + 0.0018 * kotlin.math.abs(balance)) * hScale)
    val lo = mid * (1.0 - halfSpread)
    val hi = mid * (1.0 + halfSpread)
    val actPct = (mid / anchor - 1.0) * 100.0
    return ScenarioBand(mid, lo, hi, actPct)
}

fun fmtNum(x: Double): String {
    var s = String.format(java.util.Locale.US, "%,.6f", x).trimEnd('0').trimEnd('.')
    return s.ifBlank { "0" }
}
