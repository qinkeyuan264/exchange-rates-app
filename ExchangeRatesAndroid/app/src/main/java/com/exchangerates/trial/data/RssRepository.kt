package com.exchangerates.trial.data

import org.xmlpull.v1.XmlPullParser
import org.xmlpull.v1.XmlPullParserFactory
import java.io.StringReader

object RssFeeds {
    val pairs: List<Pair<String, String>> = listOf(
        "Google 新闻 · 外汇/汇率" to
            "https://news.google.com/rss/search?q=forex+OR+FX+OR+%E6%B1%87%E7%8E%87&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
        "Google 新闻 · 股市/公司" to
            "https://news.google.com/rss/search?q=%E8%82%A1%E5%B8%82+OR+stock+market+OR+IPO&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
        "纽约时报 · 商业" to "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml",
        "BBC · 商业" to "https://feeds.bbci.co.uk/news/business/rss.xml",
        "Yahoo Finance · 头条" to "https://finance.yahoo.com/news/rssindex",
        "CNBC · 头条" to "https://www.cnbc.com/id/100003114/device/rss/rss.html",
        "MarketWatch · 头条" to "https://feeds.marketwatch.com/marketwatch/topstories/",
        "Google 新闻 · 宏观/央行" to
            "https://news.google.com/rss/search?q=%E5%A4%AE%E8%A1%8C+OR+GDP+OR+inflation+OR+%E9%99%8D%E6%81%AF&hl=zh-CN&gl=CN&ceid=CN:zh-Hans",
        // Russia-friendly sources (often reachable on RU networks)
        "РБК · Экономика" to "https://www.rbc.ru/rss/news.xml",
        "ТАСС · Экономика" to "https://tass.ru/rss/v2.xml?sections=ekonomika",
        "РИА Новости · Экономика" to "https://ria.ru/export/rss2/economy/index.xml",
    )
}

class RssRepository {
    fun fetchCombined(): Pair<List<RssItem>, List<String>> {
        val combined = mutableListOf<RssItem>()
        val errors = mutableListOf<String>()
        val seen = HashSet<String>()
        for ((src, url) in RssFeeds.pairs) {
            try {
                val xml = ApiHttp.get(url, accept = "application/rss+xml, application/xml, text/xml, */*")
                parseRssItems(xml).take(28).forEach { e ->
                    val key = e.title.take(220)
                    if (key.isBlank() || key in seen) return@forEach
                    seen.add(key)
                    combined.add(e)
                }
            } catch (ex: Exception) {
                errors += "$src：${ex.message ?: ex.javaClass.simpleName}"
            }
        }
        return combined.take(120) to errors
    }

    private fun parseRssItems(xml: String): List<RssItem> {
        val p = XmlPullParserFactory.newInstance().newPullParser()
        p.setInput(StringReader(xml))
        var ev = p.eventType
        val out = mutableListOf<RssItem>()
        while (ev != XmlPullParser.END_DOCUMENT) {
            if (ev == XmlPullParser.START_TAG && (p.name == "item" || p.name == "entry")) {
                var title = ""
                var link = ""
                ev = p.next()
                while (!(ev == XmlPullParser.END_TAG && (p.name == "item" || p.name == "entry"))) {
                    if (ev == XmlPullParser.START_TAG) {
                        when (p.name) {
                            "title" -> title = readOneTagText(p)
                            "link" -> {
                                val href = p.getAttributeValue(null, "href")
                                link = if (!href.isNullOrBlank()) href.trim() else readOneTagText(p)
                            }
                        }
                    }
                    ev = p.next()
                }
                if (title.isNotBlank()) out += RssItem(title, link)
            }
            ev = p.next()
        }
        return out
    }

    private fun readOneTagText(p: XmlPullParser): String {
        val tag = p.name ?: return ""
        val sb = StringBuilder()
        var e = p.next()
        while (!(e == XmlPullParser.END_TAG && p.name == tag)) {
            if (e == XmlPullParser.TEXT) sb.append(p.text)
            e = p.next()
        }
        return sb.toString().trim()
    }
}
