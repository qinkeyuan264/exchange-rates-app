package com.exchangerates.trial.data

data class CurrencyRow(val code: String, val display: String)

data class RateSnapshot(
    val base: String,
    val quote: String,
    val date: String,
    val rate: Double,
)

data class RssItem(
    val title: String,
    val link: String,
    val pub: String = "",
)

data class ChartPoint(val label: String, val value: Double)

data class UsdRatesSnapshot(
    val base: String = "USD",
    val date: String,
    val rates: Map<String, Double>,
    val source: String,
)
