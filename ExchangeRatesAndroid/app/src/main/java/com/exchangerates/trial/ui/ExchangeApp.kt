package com.exchangerates.trial.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ShowChart
import androidx.compose.material.icons.filled.SwapHoriz
import androidx.compose.material.icons.outlined.Article
import androidx.compose.material.icons.outlined.Psychology
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.net.toUri
import com.exchangerates.trial.data.CurrencyRow
import com.exchangerates.trial.domain.ChartRangeId
import com.exchangerates.trial.domain.fmtNum
import com.exchangerates.trial.viewmodel.AppUiState
import com.exchangerates.trial.ui.components.RateLineChart
import com.exchangerates.trial.viewmodel.AppViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import android.content.Intent

@Composable
fun ExchangeApp(vm: AppViewModel) {
    val state by vm.state.collectAsStateWithLifecycle()
    var tab by remember { mutableIntStateOf(0) }
    val titles = listOf("换算与走势", "财经资讯", "走势推演")
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("汇率试错 Android") },
                colors = TopAppBarDefaults.topAppBarColors(
                    containerColor = MaterialTheme.colorScheme.primaryContainer,
                    titleContentColor = MaterialTheme.colorScheme.onPrimaryContainer,
                ),
            )
        },
        bottomBar = {
            NavigationBar {
                titles.forEachIndexed { i, label ->
                    NavigationBarItem(
                        selected = tab == i,
                        onClick = {
                            tab = i
                            if (i == 1 && state.news.isEmpty() && !state.newsLoading) vm.refreshNews()
                        },
                        icon = {
                            Icon(
                                imageVector = when (i) {
                                    0 -> Icons.Filled.ShowChart
                                    1 -> Icons.Outlined.Article
                                    else -> Icons.Outlined.Psychology
                                },
                                contentDescription = null,
                            )
                        },
                        label = { Text(label, maxLines = 1, fontSize = 11.sp) },
                    )
                }
            }
        },
    ) { padding ->
        Box(
            Modifier
                .fillMaxSize()
                .padding(padding),
        ) {
            when (tab) {
                0 -> ConvertTab(vm, state)
                1 -> NewsTab(vm, state)
                else -> ForecastTab(vm, state)
            }
        }
    }
}

@Composable
private fun ConvertTab(vm: AppViewModel, state: AppUiState) {
    var pickBase by remember { mutableStateOf(false) }
    var pickQuote by remember { mutableStateOf(false) }
    Column(
        Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
    ) {
        Text(state.status, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        state.rateError?.let { Text(it, color = Color(0xFFB91C1C), style = MaterialTheme.typography.bodySmall) }
        state.currenciesError?.let { Text("货币列表：$it", color = Color(0xFFB91C1C), style = MaterialTheme.typography.bodySmall) }
        state.chartError?.let { Text("走势：$it", color = Color(0xFFB91C1C), style = MaterialTheme.typography.bodySmall) }
        Spacer(Modifier.height(8.dp))
        state.snapshot?.let { s ->
            Text(
                "1 ${s.base} ≈ ${fmtNum(s.rate)} ${s.quote}",
                style = MaterialTheme.typography.headlineSmall,
                color = MaterialTheme.colorScheme.primary,
            )
            Text("Frankfurter 日：${s.date}", style = MaterialTheme.typography.bodySmall)
        }
        state.refLine?.let { Text(it, style = MaterialTheme.typography.bodySmall) }
        Spacer(Modifier.height(12.dp))
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Column(Modifier.weight(1f)) {
                Text("基准", style = MaterialTheme.typography.labelSmall)
                TextButton(onClick = { pickBase = true }) {
                    Text(state.baseCode, style = MaterialTheme.typography.titleMedium)
                }
            }
            IconButton(onClick = { vm.swap() }) {
                Icon(Icons.Filled.SwapHoriz, contentDescription = "互换")
            }
            Column(Modifier.weight(1f)) {
                Text("报价", style = MaterialTheme.typography.labelSmall)
                TextButton(onClick = { pickQuote = true }) {
                    Text(state.quoteCode, style = MaterialTheme.typography.titleMedium)
                }
            }
        }
        OutlinedTextField(
            value = state.leftAmount,
            onValueChange = { vm.setLeftAmount(it) },
            label = { Text("金额（基准）") },
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
        )
        OutlinedTextField(
            value = state.rightAmount,
            onValueChange = { vm.setRightAmount(it) },
            label = { Text("金额（报价）") },
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Decimal),
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
        )
        Spacer(Modifier.height(16.dp))
        Text("走势", style = MaterialTheme.typography.titleMedium)
        Row(
            Modifier
                .fillMaxWidth()
                .horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(6.dp),
        ) {
            ChartRangeId.entries.forEach { r ->
                FilterChip(
                    selected = state.chartRange == r,
                    onClick = { vm.setChartRange(r) },
                    label = { Text(r.label, fontSize = 11.sp) },
                )
            }
        }
        Spacer(Modifier.height(8.dp))
        if (state.chartLoading) {
            CircularProgressIndicator(Modifier.align(Alignment.CenterHorizontally))
        } else {
            RateLineChart(state.chartPoints)
            Text(
                "提示：点击/拖动折线可查看该点日期与数值",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Button(onClick = { vm.refreshRatesAndChart() }, Modifier.fillMaxWidth()) {
            Text("刷新汇率与走势")
        }
        if (pickBase) {
            CurrencyPickerDialog(state.currencies, state.baseCode, { pickBase = false }) { vm.setBase(it) }
        }
        if (pickQuote) {
            CurrencyPickerDialog(state.currencies, state.quoteCode, { pickQuote = false }) { vm.setQuote(it) }
        }
    }
}

@Composable
private fun CurrencyPickerDialog(
    all: List<CurrencyRow>,
    current: String,
    onDismiss: () -> Unit,
    onPick: (String) -> Unit,
) {
    var q by remember { mutableStateOf("") }
    var manual by remember { mutableStateOf(current) }
    val list = remember(q, all) {
        val q2 = q.trim().lowercase()
        if (q2.isEmpty()) all else all.filter { it.code.lowercase().contains(q2) || it.display.lowercase().contains(q2) }
    }
    AlertDialog(
        onDismissRequest = onDismiss,
        confirmButton = {
            TextButton(
                onClick = {
                    val code = manual.trim().uppercase()
                    if (code.length == 3) {
                        onPick(code)
                    }
                    onDismiss()
                },
            ) { Text("应用") }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("关闭") } },
        title = { Text("选择货币") },
        text = {
            Column {
                OutlinedTextField(
                    value = q,
                    onValueChange = { q = it },
                    label = { Text("筛选") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = manual,
                    onValueChange = { manual = it },
                    label = { Text("手动输入 3 位代码（例如 USD）") },
                    singleLine = true,
                    modifier = Modifier.fillMaxWidth().padding(top = 8.dp),
                )
                if (list.isEmpty()) {
                    Text(
                        "列表为空：网络可能受限。可直接在上面手动输入 USD/CNY/RUB 等后点「应用」。",
                        color = Color(0xFFB91C1C),
                        style = MaterialTheme.typography.bodySmall,
                        modifier = Modifier.padding(top = 6.dp),
                    )
                }
                LazyColumn(Modifier.height(320.dp)) {
                    items(list) { row ->
                        Text(
                            row.display,
                            Modifier
                                .fillMaxWidth()
                                .clickable {
                                    onPick(row.code)
                                    onDismiss()
                                }
                                .padding(vertical = 10.dp),
                        )
                    }
                }
            }
        },
    )
}

@Composable
private fun NewsTab(vm: AppViewModel, state: AppUiState) {
    val ctx = LocalContext.current
    Column(Modifier.fillMaxSize().padding(16.dp)) {
        Button(onClick = { vm.refreshNews() }, Modifier.fillMaxWidth()) {
            Text("刷新资讯")
        }
        Text(state.status, Modifier.padding(top = 8.dp))
        state.newsError?.let { Text(it, color = Color(0xFFB91C1C), style = MaterialTheme.typography.bodySmall) }
        if (state.newsLoading) {
            CircularProgressIndicator(Modifier.padding(top = 24.dp).align(Alignment.CenterHorizontally))
        }
        LazyColumn(
            Modifier
                .padding(top = 8.dp)
                .weight(1f)
                .fillMaxWidth(),
        ) {
            items(state.news) { item ->
                Card(
                    Modifier
                        .fillMaxWidth()
                        .padding(vertical = 4.dp)
                        .clickable {
                            if (item.link.isNotBlank()) {
                                ctx.startActivity(Intent(Intent.ACTION_VIEW, item.link.toUri()))
                            }
                        },
                ) {
                    Text(
                        item.title,
                        Modifier.padding(12.dp),
                        style = MaterialTheme.typography.bodyLarge,
                    )
                }
            }
        }
    }
}

@Composable
private fun ForecastTab(vm: AppViewModel, state: AppUiState) {
    Column(
        Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(16.dp),
    ) {
        Text(
            "聚合 RSS 标题语境；锚定价来自换算区。非投资建议。",
            style = MaterialTheme.typography.bodySmall,
        )
        state.forecastError?.let { Text(it, color = Color(0xFFB91C1C), style = MaterialTheme.typography.bodySmall) }
        Spacer(Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(14, 30, 90).forEach { d ->
                FilterChip(
                    selected = state.forecastHorizon == d,
                    onClick = { vm.setForecastHorizon(d) },
                    label = { Text("${d}日") },
                )
            }
        }
        Button(onClick = { vm.refreshForecast() }, Modifier.fillMaxWidth().padding(vertical = 8.dp)) {
            Text("拉取最新资讯并整理推演")
        }
        if (state.forecastLoading) {
            CircularProgressIndicator(Modifier.align(Alignment.CenterHorizontally))
        }
        state.sentiment?.let { (p, n, neu) ->
            Spacer(Modifier.height(8.dp))
            Text("偏多 $p  ·  中性 $neu  ·  偏空 $n", style = MaterialTheme.typography.titleSmall)
        }
        Text(
            state.forecastText.ifBlank { "点按钮整理推演。" },
            Modifier.padding(top = 8.dp),
            style = MaterialTheme.typography.bodyMedium,
        )
    }
}
