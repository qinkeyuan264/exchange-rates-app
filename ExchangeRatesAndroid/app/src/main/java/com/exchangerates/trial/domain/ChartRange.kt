package com.exchangerates.trial.domain

import java.time.LocalDate

enum class ChartRangeId(val label: String) {
    D1("1日"),
    D5("5日"),
    M1("1个月"),
    Y1("1年"),
    Y5("5年"),
    MAX("最大(约30年)"),
    ;

    fun toDates(): Triple<LocalDate, LocalDate, String?> {
        val end = LocalDate.now()
        return when (this) {
            D1 -> Triple(end.minusDays(1), end, null)
            D5 -> Triple(end.minusDays(4), end, null)
            M1 -> Triple(end.minusDays(30), end, null)
            Y1 -> Triple(end.minusDays(365), end, "week")
            Y5 -> Triple(end.minusDays(365 * 5), end, "month")
            MAX -> Triple(end.minusDays(365 * 30), end, "year")
        }
    }
}
