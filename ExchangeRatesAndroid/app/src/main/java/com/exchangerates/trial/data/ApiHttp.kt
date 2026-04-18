package com.exchangerates.trial.data

import okhttp3.OkHttpClient
import okhttp3.Request
import java.util.concurrent.TimeUnit

object ApiHttp {
    val client: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(25, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .build()

    fun get(url: String, accept: String = "application/json"): String {
        val req = Request.Builder()
            .url(url)
            .header(
                "User-Agent",
                "Mozilla/5.0 ExchangeRatesTrial-Android/1.0",
            )
            .header("Accept", accept)
            .get()
            .build()
        ApiHttp.client.newCall(req).execute().use { resp ->
            val body = resp.body?.string().orEmpty()
            if (!resp.isSuccessful) {
                val snip = body.take(240).replace("\n", " ").replace("\r", " ")
                throw RuntimeException("HTTP ${resp.code}（${req.url.host}）: $snip")
            }
            if (body.isBlank()) throw RuntimeException("空响应（${req.url.host}）")
            return body
        }
    }
}
