package com.exchangerates.trial.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.exchangerates.trial.data.ChartPoint
import com.exchangerates.trial.data.CurrencyRow
import com.exchangerates.trial.data.FrankfurterRepository
import com.exchangerates.trial.data.AltRatesRepository
import com.exchangerates.trial.data.OpenErRepository
import com.exchangerates.trial.data.RateSnapshot
import com.exchangerates.trial.data.RssItem
import com.exchangerates.trial.data.RssRepository
import com.exchangerates.trial.domain.ChartRangeId
import com.exchangerates.trial.domain.fmtNum
import com.exchangerates.trial.domain.heuristicScenarioBand
import com.exchangerates.trial.domain.pickRelated
import com.exchangerates.trial.domain.titleToneDelta
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

data class AppUiState(
    val status: String = "准备就绪",
    val currencies: List<CurrencyRow> = emptyList(),
    val currenciesError: String? = null,
    val baseCode: String = "CNY",
    val quoteCode: String = "RUB",
    val leftAmount: String = "1",
    val rightAmount: String = "",
    val subMeta: String = "更新时间：-",
    val refLine: String? = null,
    val snapshot: RateSnapshot? = null,
    val rateError: String? = null,
    val chartRange: ChartRangeId = ChartRangeId.Y1,
    val chartPoints: List<ChartPoint> = emptyList(),
    val chartLoading: Boolean = false,
    val chartError: String? = null,
    val news: List<RssItem> = emptyList(),
    val newsLoading: Boolean = false,
    val newsError: String? = null,
    val rssCache: List<RssItem> = emptyList(),
    val forecastHorizon: Int = 30,
    val forecastText: String = "",
    val sentiment: Triple<Int, Int, Int>? = null,
    val forecastLoading: Boolean = false,
    val forecastError: String? = null,
)

class AppViewModel : ViewModel() {
    private val ff = FrankfurterRepository()
    private val openEr = OpenErRepository()
    private val rssRepo = RssRepository()
    private val alt = AltRatesRepository()

    private var lastEdited: String = "L"

    private val _state = MutableStateFlow(AppUiState())
    val state: StateFlow<AppUiState> = _state.asStateFlow()

    init {
        // 先塞一份内置常用币种，确保“选择货币”永不空白（即使网络全失败）
        _state.update { it.copy(currencies = defaultHardCurrencies()) }
        loadCurrencies()
        refreshRatesAndChart()
    }

    private fun defaultHardCurrencies(): List<CurrencyRow> {
        val hard = listOf(
            "USD","EUR","CNY","RUB","GBP","JPY","HKD","KRW","AUD","CAD","CHF","SGD",
            "SEK","NOK","DKK","INR","THB","TRY","AED","SAR","BRL","MXN","ZAR","PLN","CZK","HUF","NZD",
        ).distinct()
        return hard.map { CurrencyRow(it, it) }
    }

    fun loadCurrencies() {
        viewModelScope.launch {
            _state.update { it.copy(status = "正在加载货币列表…", currenciesError = null, currencies = it.currencies.ifEmpty { defaultHardCurrencies() }) }
            runCatching {
                withContext(Dispatchers.IO) { ff.fetchCurrencies() }
            }.onSuccess { list ->
                _state.update { it.copy(currencies = list, currenciesError = null, status = "货币列表已就绪") }
            }.onFailure { e ->
                // 回退：用 open.er-api 的币种表（至少让“选择货币”有内容）
                val fb = runCatching {
                    withContext(Dispatchers.IO) { openEr.fetchRatesUsd() }
                }.getOrNull()
                val rows = if (fb != null) {
                    val (m, _meta) = fb
                    m.keys.sorted().map { code -> CurrencyRow(code, "$code") }
                } else {
                    emptyList()
                }
                // 再回退：jsdelivr currency-api（通常在 RU 网络更容易访问）
                val fb2 = runCatching {
                    withContext(Dispatchers.IO) { alt.fetchUsdRates() }
                }.getOrNull()
                val rows2 = fb2?.rates?.keys?.sorted()?.map { code -> CurrencyRow(code, "$code") } ?: emptyList()
                val hard = defaultHardCurrencies()
                _state.update {
                    it.copy(
                        currencies = when {
                            rows.isNotEmpty() -> rows
                            rows2.isNotEmpty() -> rows2
                            it.currencies.isNotEmpty() -> it.currencies
                            else -> hard
                        },
                        currenciesError = e.message ?: e.javaClass.simpleName,
                        status = when {
                            rows.isNotEmpty() -> "货币列表回退已就绪（open.er-api）"
                            rows2.isNotEmpty() -> "货币列表回退已就绪（jsdelivr）"
                            else -> "货币列表回退：已使用内置常用币种（网络可能受限）"
                        },
                    )
                }
            }
        }
    }

    fun setBase(code: String) {
        _state.update { it.copy(baseCode = code.uppercase()) }
        refreshRatesAndChart()
    }

    fun setQuote(code: String) {
        _state.update { it.copy(quoteCode = code.uppercase()) }
        refreshRatesAndChart()
    }

    fun setLeftAmount(s: String) {
        lastEdited = "L"
        _state.update { it.copy(leftAmount = s) }
        recalcFromLeft()
    }

    fun setRightAmount(s: String) {
        lastEdited = "R"
        _state.update { it.copy(rightAmount = s) }
        recalcFromRight()
    }

    fun swap() {
        val s = _state.value
        _state.update {
            it.copy(
                baseCode = s.quoteCode,
                quoteCode = s.baseCode,
                leftAmount = s.rightAmount.ifBlank { "1" },
            )
        }
        recalcFromLeft()
        refreshRatesAndChart()
    }

    fun setChartRange(r: ChartRangeId) {
        _state.update { it.copy(chartRange = r) }
        loadChartOnly()
    }

    fun setForecastHorizon(days: Int) {
        _state.update { it.copy(forecastHorizon = days) }
        val cache = _state.value.rssCache
        if (cache.isNotEmpty()) {
            val triple = sentimentCounts(cache, _state.value.baseCode, _state.value.quoteCode)
            _state.update {
                it.copy(
                    sentiment = triple,
                    forecastText = buildForecastBody(cache, emptyList(), triple),
                )
            }
        }
    }

    fun refreshRatesAndChart() {
        viewModelScope.launch {
            val st = _state.value
            val base = st.baseCode
            val quote = st.quoteCode
            _state.update { it.copy(status = "正在更新汇率…", rateError = null) }
            val snapPrimary = runCatching {
                withContext(Dispatchers.IO) { ff.fetchRate(base, quote) }
            }.getOrNull()
            val ref = withContext(Dispatchers.IO) { openEr.fetchCross(base, quote) }
            val ref2 = runCatching {
                withContext(Dispatchers.IO) {
                    val usd = alt.fetchUsdRates()
                    val r = alt.crossFromUsd(base, quote, usd)
                    if (r != null) (r to usd.date) else null
                }
            }.getOrNull()
            val snap = snapPrimary ?: ref?.let { (r, meta) ->
                RateSnapshot(base, quote, meta.ifBlank { "-" }, r)
            } ?: ref2?.let { (r, d) ->
                RateSnapshot(base, quote, d.ifBlank { "-" }, r)
            }
            _state.update {
                it.copy(
                    snapshot = snap,
                    rateError = if (snap == null) "汇率拉取失败：Frankfurter / open.er-api / jsdelivr 均失败" else null,
                    subMeta = snap?.let { sn ->
                        when {
                            snapPrimary != null -> "上次：${sn.date}（Frankfurter）"
                            ref != null -> "上次：${sn.date}（open.er-api）"
                            else -> "上次：${sn.date}（jsdelivr）"
                        }
                    } ?: it.subMeta,
                    refLine = ref?.let { (r, m) ->
                        "参考（open.er-api）：1 $base ≈ ${fmtNum(r)} $quote" +
                            if (m.isNotBlank()) " · $m" else ""
                    },
                )
            }
            when (lastEdited) {
                "L" -> recalcFromLeft()
                else -> recalcFromRight()
            }
            if (snap != null) {
                _state.update { it.copy(status = "汇率已更新") }
            } else {
                _state.update { it.copy(status = "汇率拉取失败", rateError = it.rateError ?: "unknown") }
            }
            loadChartOnly()
        }
    }

    private fun loadChartOnly() {
        viewModelScope.launch {
            val st = _state.value
            val base = st.baseCode
            val quote = st.quoteCode
            _state.update { it.copy(chartLoading = true, chartError = null) }
            val trip = st.chartRange.toDates()
            val res = runCatching {
                withContext(Dispatchers.IO) {
                    ff.fetchTimeSeries(base, quote, trip.first, trip.second, trip.third)
                }
            }
            val raw = res.getOrElse { emptyList() }
            val pts = raw.map { ChartPoint(it.first, it.second) }
            _state.update {
                it.copy(
                    chartPoints = pts,
                    chartLoading = false,
                    chartError = if (pts.isEmpty() && res.isFailure) (res.exceptionOrNull()?.message ?: "走势拉取失败") else null,
                    status = if (pts.isEmpty()) "走势暂无数据" else "走势加载完成",
                )
            }
        }
    }

    private fun recalcFromLeft() {
        val st = _state.value
        val rate = st.snapshot?.rate ?: return
        val left = st.leftAmount.replace(",", "").toDoubleOrNull() ?: 1.0
        val right = left * rate
        _state.update { it.copy(rightAmount = fmtNum(right)) }
    }

    private fun recalcFromRight() {
        val st = _state.value
        val rate = st.snapshot?.rate ?: return
        if (rate == 0.0) return
        val right = st.rightAmount.replace(",", "").toDoubleOrNull() ?: return
        val left = right / rate
        _state.update { it.copy(leftAmount = fmtNum(left)) }
    }

    fun refreshNews() {
        viewModelScope.launch {
            _state.update { it.copy(newsLoading = true, newsError = null, status = "正在拉取资讯…") }
            val (list, err) = withContext(Dispatchers.IO) { rssRepo.fetchCombined() }
            _state.update {
                it.copy(
                    news = list,
                    rssCache = list,
                    newsLoading = false,
                    newsError = if (list.isEmpty() && err.isNotEmpty()) err.joinToString("；") else null,
                    status = if (list.isNotEmpty()) "共 ${list.size} 条资讯" else "资讯加载失败",
                )
            }
            if (err.isNotEmpty()) {
                _state.update { s -> s.copy(status = s.status + "（部分源失败）") }
            }
        }
    }

    fun refreshForecast() {
        viewModelScope.launch {
            _state.update { it.copy(forecastLoading = true, forecastError = null, status = "正在拉取 RSS…") }
            val (list, err) = withContext(Dispatchers.IO) { rssRepo.fetchCombined() }
            val st = _state.value
            val triple = sentimentCounts(list, st.baseCode, st.quoteCode)
            val text = buildForecastBody(list, err, triple)
            _state.update {
                it.copy(
                    rssCache = list,
                    forecastLoading = false,
                    sentiment = triple,
                    forecastText = text,
                    forecastError = if (list.isEmpty() && err.isNotEmpty()) err.joinToString("；") else null,
                    status = "推演已更新",
                )
            }
        }
    }

    private fun sentimentCounts(entries: List<RssItem>, base: String, quote: String): Triple<Int, Int, Int> {
        val (matched, _) = pickRelated(entries, base, quote, 32)
        var pos = 0
        var neg = 0
        var neu = 0
        for (e in matched) {
            when (titleToneDelta(e.title)) {
                1 -> pos++
                -1 -> neg++
                else -> neu++
            }
        }
        return Triple(pos, neg, neu)
    }

    private fun buildForecastBody(
        entries: List<RssItem>,
        errors: List<String>,
        sentiment: Triple<Int, Int, Int>,
    ): String {
        if (entries.isEmpty()) {
            return "未能获取 RSS。" + if (errors.isNotEmpty()) "\n" + errors.joinToString("；") else ""
        }
        val st = _state.value
        val base = st.baseCode
        val quote = st.quoteCode
        val hd = st.forecastHorizon
        val sb = StringBuilder()
        val (matched, strong) = pickRelated(entries, base, quote, 32)
        val pos = sentiment.first
        val neg = sentiment.second
        val neu = sentiment.third

        sb.appendLine("货币对：$base/$quote")
        sb.appendLine("观察尺度（文案用）：今后约 ${hd} 日")
        sb.appendLine(
            "RSS 聚合 ${entries.size} 条，列出相关 ${matched.size} 条" +
                if (strong) "（关键词命中）" else "（广谱退回）",
        )
        sb.appendLine()
        val thr = maxOf(1, matched.size / 8)
        val tone = when {
            pos > neg + thr -> "偏多"
            neg > pos + thr -> "偏空"
            else -> "分歧或中性表述居多"
        }
        sb.appendLine("标题用词归纳：公开讨论相对「$tone」。")
        sb.appendLine()

        val snap = st.snapshot
        if (snap != null && snap.base.equals(base, true) && snap.quote.equals(quote, true) && snap.rate > 0) {
            val band = heuristicScenarioBand(snap.rate, pos, neg, neu, hd)
            if (band != null) {
                sb.appendLine("──── 情景量化（启发式）────")
                sb.appendLine("锚定价：1 $base ≈ ${fmtNum(snap.rate)} $quote")
                sb.appendLine("情景参考中位：1 $base ≈ ${fmtNum(band.mid)} $quote（约 ${"%+.2f".format(band.deltaPct)}%）")
                sb.appendLine("粗略区间：${fmtNum(band.low)} ～ ${fmtNum(band.high)} $quote / 1 $base")
                sb.appendLine()
            }
        } else {
            sb.appendLine("（无当前货币对锚定价时仅显示定性内容；请先更新换算区汇率。）")
            sb.appendLine()
        }
        if (errors.isNotEmpty()) {
            sb.appendLine("部分源失败：${errors.take(5).joinToString("；")}")
            sb.appendLine()
        }
        matched.forEachIndexed { i, e ->
            sb.appendLine("${i + 1}. ${e.title}")
            if (e.link.isNotBlank()) sb.appendLine("   ${e.link}")
        }
        sb.appendLine()
        sb.appendLine("点击资讯页可复制链接；专家观点以原文为准。非投资建议。")
        return sb.toString()
    }
}
