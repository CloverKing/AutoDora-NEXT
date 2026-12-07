package com.autodora.next.ui

import android.widget.Toast
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.RestartAlt
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.autodora.next.R
import com.autodora.next.data.AppSettings
import com.autodora.next.data.TeamPresetRecord
import com.autodora.next.data.TeamPresetRepository
import com.autodora.next.model.*

/**
 * Classic Puzzle & Dragons (パズル＆ドラゴンズ / 智龙迷城) Native Strategy Tab —
 * delegates to [PadUnifiedStrategyTab] for 100% 6-drawer TOS grouping & Floating Drawer parity.
 */
@Composable
internal fun PadClassicStrategyTab(
    settings: AppSettings,
    presets: List<TeamPresetRecord>,
    onUpdateSettings: ((AppSettings) -> AppSettings) -> Unit,
    onSavePreset: (TeamBasePreset, Boolean) -> Unit,
    onResetStrategy: () -> Unit,
    onShowHelp: (String, String) -> Unit
) {
    PadUnifiedStrategyTab(
        isClassic = true,
        settings = settings,
        presets = presets,
        onUpdateSettings = onUpdateSettings,
        onSavePreset = onSavePreset,
        onResetStrategy = onResetStrategy,
        onShowHelp = onShowHelp
    )
}

/**
 * Unified 6-Drawer Strategy Workbench shared by Classic P&D (`isClassic = true`) and P&D 0 (`isClassic = false`):
 * 1:1 grouped & color-coded to Tower of Saviors (`UnifiedStrategyTab`) and `OverlayTuningDrawer`:
 *   ① 目标与连击 (Indigo)
 *   ② 属性与珠数 (Teal — min colors, required first-wave elements, unmatchable mask, full 5-column matrix)
 *   ③ 觉醒与形态 (Amber — VDP 3×3, FUA, SFUA, Heart L, L, T, Cross, L-Unlock, Cross Super-Blind, Nail)
 *   ④ 机关与妨碍 (Crimson — Blind board sweep, Fixed Start, Bomb/Poison/Mortal/Jammer, Roulette extract)
 *   ⑤ 预算与起手 (Blue — Steps, Beam compute, Diagonal move, Start position)
 *   ⑥ 预设与棋盘 (Purple — Board spec, 6 built-in presets, Split-3 / First-wave-only / 4+ orb policy)
 * Zero parenthetical explanatory text on any option — all explanations reside in each drawer's `(?)` help!
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun PadUnifiedStrategyTab(
    isClassic: Boolean,
    settings: AppSettings,
    presets: List<TeamPresetRecord>,
    onUpdateSettings: ((AppSettings) -> AppSettings) -> Unit,
    onSavePreset: (TeamBasePreset, Boolean) -> Unit,
    onResetStrategy: () -> Unit,
    onShowHelp: (String, String) -> Unit
) {
    val ctx = LocalContext.current
    val isDark = MaterialTheme.colorScheme.surface.luminance() < 0.5f
    val profile = if (isClassic) GameProfile.PAD_CLASSIC else GameProfile.PAD0
    val gamePresets = remember(presets, profile) {
        val list = presets.filter { it.preset.gameProfile == profile }
        if (list.isNotEmpty()) list else TeamPresetRepository.defaultBuiltInPresetsForGame(profile)
            .map { TeamPresetRecord(it, isBuiltIn = true, updatedAtMs = 0L) }
    }
    val activePresetId = if (isClassic) settings.padClassicActivePresetId else settings.pad0ActivePresetId
    val activeRecord = gamePresets.firstOrNull { it.preset.id == activePresetId } ?: gamePresets.first()
    val preset = activeRecord.preset
    val cfg = preset.baseConfig

    fun updateCfg(transform: (RuleConfig) -> RuleConfig) {
        onSavePreset(
            preset.copy(
                baseConfig = transform(cfg).copy(
                    padClassicMode = isClassic,
                    pad0Mode = !isClassic
                )
            ),
            activeRecord.isBuiltIn
        )
    }

    val activeBoardSpec = if (isClassic) settings.padClassicBoardSpec else settings.pad0BoardSpec
    val sysMaxSteps = if (isClassic) settings.padClassicMaxSteps else settings.pad0MaxSteps
    val maxStepsUpper = if (isClassic) 160 else 120
    val stepPresets = if (isClassic) listOf(30, 45, 60, 80, 100, 120) else listOf(28, 40, 52, 64, 80, 100)

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 8.dp, vertical = 5.dp),
        verticalArrangement = Arrangement.spacedBy(5.dp)
    ) {
        // ==================== Top Compact Active Strategy Header ====================
        Surface(
            shape = RoundedCornerShape(11.dp),
            color = if (isDark) MaterialTheme.colorScheme.surfaceContainerHigh else MaterialTheme.colorScheme.secondaryContainer.copy(alpha = 0.55f),
            border = BorderStroke(
                width = 1.dp,
                color = DrawerAccentColors.Purple.copy(alpha = if (isDark) 0.55f else 0.30f)
            ),
            modifier = Modifier.fillMaxWidth()
        ) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 9.dp, vertical = 5.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween
            ) {
                Column(modifier = Modifier.weight(1f).padding(end = 8.dp)) {
                    Text(
                        text = "${stringResource(if (isClassic) R.string.game_profile_pad_classic else R.string.game_profile_pad0)} · ${preset.name}",
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Bold,
                        color = if (isDark) Color.White else MaterialTheme.colorScheme.onSurface
                    )
                    Text(
                        text = LocaleHelper.goalSummary(ctx, cfg) + " · " + if (isClassic) {
                            LocaleHelper.padClassicDamageStyleLabel(ctx, cfg.padClassicDamageStyle)
                        } else {
                            LocaleHelper.pad0DamageStyleLabel(ctx, cfg.pad0DamageStyle)
                        },
                        fontSize = 10.5.sp,
                        lineHeight = 14.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                }
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    Surface(
                        onClick = onResetStrategy,
                        shape = RoundedCornerShape(8.dp),
                        color = MaterialTheme.colorScheme.surface,
                        border = BorderStroke(1.dp, MaterialTheme.colorScheme.outline)
                    ) {
                        Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier.padding(horizontal = 7.dp, vertical = 3.5.dp)
                        ) {
                            Icon(Icons.Outlined.RestartAlt, contentDescription = null, modifier = Modifier.size(14.dp))
                            Spacer(Modifier.width(3.dp))
                            Text(
                                text = stringResource(R.string.btn_reset_strategy),
                                fontSize = 11.5.sp,
                                lineHeight = 14.sp,
                                maxLines = 1,
                                fontWeight = FontWeight.Medium
                            )
                        }
                    }
                    HelpCircleButton(
                        onClick = {
                            onShowHelp(
                                ctx.getString(if (isClassic) R.string.help_pad_classic_strategy_overview_title else R.string.help_pad0_strategy_overview_title),
                                ctx.getString(if (isClassic) R.string.help_pad_classic_strategy_overview_body else R.string.help_pad0_strategy_overview_body)
                            )
                        }
                    )
                }
            }
        }

        // ==================== Drawer ①: 目标与连击 (Indigo) ====================
        val goalGroup = cfg.goalMode.normalizedGroup()
        val card1Summary = buildList {
            add(LocaleHelper.goalSummary(ctx, cfg))
            add(if (isClassic) LocaleHelper.padClassicDamageStyleLabel(ctx, cfg.padClassicDamageStyle) else LocaleHelper.pad0DamageStyleLabel(ctx, cfg.pad0DamageStyle))
            if (cfg.minTotalCombo > 0) add("≥${cfg.minTotalCombo}C")
            if (cfg.exactTotalCombo >= 0) add("=${cfg.exactTotalCombo}C")
            if (cfg.maxTotalCombo >= 0) add("≤${cfg.maxTotalCombo}C")
            if (cfg.comboParity == ComboParity.ODD) add(stringResource(R.string.combo_type_odd))
            if (cfg.comboParity == ComboParity.EVEN) add(stringResource(R.string.combo_type_even))
            if (cfg.disableCascades) add(stringResource(R.string.pad_sw_no_cascade))
        }.joinToString(" · ")
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.unified_group_goal_combo),
            accentColor = DrawerAccentColors.Indigo,
            summaryText = card1Summary,
            highlighted = true,
            initialExpanded = true,
            onHelp = {
                onShowHelp(
                    ctx.getString(if (isClassic) R.string.help_pad_classic_goal_title else R.string.help_pad0_goal_combo_title),
                    ctx.getString(if (isClassic) R.string.help_pad_classic_goal_body else R.string.help_pad0_goal_combo_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    text = stringResource(R.string.section_goal_mode),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    CompactChoicePill(
                        label = stringResource(R.string.goal_group_high_combo),
                        selected = goalGroup == StrategyGoalMode.HIGH_COMBO,
                        onClick = {
                            updateCfg {
                                val clearMinDist = it.goalMode.normalizedGroup().let { g ->
                                    g == StrategyGoalMode.N_COLOR_BALANCE || g == StrategyGoalMode.N_COLOR_ALL
                                }
                                it.copy(
                                    goalMode = StrategyGoalMode.HIGH_COMBO,
                                    minDistinctElements = if (clearMinDist) 0 else it.minDistinctElements
                                )
                            }
                        }
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.goal_group_n_balance),
                        selected = goalGroup == StrategyGoalMode.N_COLOR_BALANCE,
                        onClick = {
                            updateCfg {
                                val n = it.goalParamN.coerceIn(2, 5)
                                it.copy(goalMode = StrategyGoalMode.N_COLOR_BALANCE, goalParamN = n, minDistinctElements = n)
                            }
                        }
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.goal_group_n_all),
                        selected = goalGroup == StrategyGoalMode.N_COLOR_ALL,
                        onClick = {
                            updateCfg {
                                val n = it.goalParamN.coerceIn(2, 6)
                                it.copy(goalMode = StrategyGoalMode.N_COLOR_ALL, goalParamN = n, minDistinctElements = n)
                            }
                        }
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.goal_group_single_x),
                        selected = goalGroup == StrategyGoalMode.SINGLE_COLOR_X_ORBS,
                        onClick = { updateCfg { it.copy(goalMode = StrategyGoalMode.SINGLE_COLOR_X_ORBS, goalParamX = it.goalParamX.coerceIn(4, 9)) } }
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.goal_group_multi_x),
                        selected = goalGroup == StrategyGoalMode.MULTI_COLOR_X_ORBS,
                        onClick = { updateCfg { it.copy(goalMode = StrategyGoalMode.MULTI_COLOR_X_ORBS, goalParamN = it.goalParamN.coerceIn(2, 5), goalParamX = it.goalParamX.coerceIn(4, 9)) } }
                    )
                }

                if (goalGroup == StrategyGoalMode.N_COLOR_BALANCE || goalGroup == StrategyGoalMode.N_COLOR_ALL || goalGroup == StrategyGoalMode.MULTI_COLOR_X_ORBS) {
                    val maxN = if (goalGroup == StrategyGoalMode.N_COLOR_ALL) 6 else 5
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp), modifier = Modifier.fillMaxWidth()) {
                        for (n in 2..maxN) {
                            CompactChoicePill(
                                label = stringResource(R.string.goal_unit_colors, n),
                                selected = cfg.goalParamN == n,
                                onClick = {
                                    updateCfg {
                                        it.copy(
                                            goalParamN = n,
                                            minDistinctElements = if (goalGroup != StrategyGoalMode.MULTI_COLOR_X_ORBS) n else it.minDistinctElements
                                        )
                                    }
                                },
                                modifier = Modifier.weight(1f)
                            )
                        }
                    }
                }

                if (goalGroup == StrategyGoalMode.SINGLE_COLOR_X_ORBS || goalGroup == StrategyGoalMode.MULTI_COLOR_X_ORBS) {
                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp), modifier = Modifier.fillMaxWidth()) {
                        for (x in 4..9) {
                            CompactChoicePill(
                                label = stringResource(R.string.goal_unit_orbs, x),
                                selected = cfg.goalParamX == x,
                                onClick = { updateCfg { it.copy(goalParamX = x) } },
                                modifier = Modifier.weight(1f)
                            )
                        }
                    }
                    if (goalGroup == StrategyGoalMode.SINGLE_COLOR_X_ORBS) {
                        Row(horizontalArrangement = Arrangement.spacedBy(4.dp), modifier = Modifier.fillMaxWidth()) {
                            CompactChoicePill(
                                label = stringResource(R.string.puzzle_elem_any),
                                selected = cfg.goalTargetElement !in 0..5,
                                onClick = { updateCfg { it.copy(goalTargetElement = -1) } },
                                modifier = Modifier.weight(1.2f)
                            )
                            for (e in 0..5) {
                                ElementColorTogglePill(
                                    elemIndex = e,
                                    selected = cfg.goalTargetElement == e,
                                    onClick = { updateCfg { it.copy(goalTargetElement = e) } },
                                    modifier = Modifier.weight(1f)
                                )
                            }
                        }
                    }
                }

                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Text(
                    text = stringResource(if (isClassic) R.string.pad_classic_damage_style_label else R.string.pad0_damage_style_label),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    if (isClassic) {
                        PadClassicDamageStyle.entries.forEach { style ->
                            CompactChoicePill(
                                label = LocaleHelper.padClassicDamageStyleLabel(ctx, style),
                                selected = cfg.padClassicDamageStyle == style,
                                onClick = { updateCfg { it.copy(padClassicDamageStyle = style) } }
                            )
                        }
                    } else {
                        Pad0DamageStyle.entries.forEach { style ->
                            CompactChoicePill(
                                label = LocaleHelper.pad0DamageStyleLabel(ctx, style),
                                selected = cfg.pad0DamageStyle == style,
                                onClick = { updateCfg { it.copy(pad0DamageStyle = style) } }
                            )
                        }
                    }
                }

                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Text(
                    text = stringResource(R.string.pad_combo_constraints_label),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    listOf(
                        0 to stringResource(R.string.pad0_combo_any),
                        7 to "≥7C",
                        10 to "≥10C",
                        12 to "≥12C"
                    ).forEach { (c, lbl) ->
                        CompactChoicePill(
                            label = lbl,
                            selected = cfg.minTotalCombo == c && cfg.exactTotalCombo < 0,
                            onClick = {
                                updateCfg {
                                    val adjMax = if (c > 0 && it.maxTotalCombo in 0 until c) -1 else it.maxTotalCombo
                                    it.copy(minTotalCombo = c, exactTotalCombo = -1, maxTotalCombo = adjMax)
                                }
                            }
                        )
                    }
                    CompactChoicePill(
                        label = if (cfg.exactTotalCombo >= 1) "=${cfg.exactTotalCombo}C" else stringResource(R.string.combo_type_exact_total),
                        selected = cfg.exactTotalCombo >= 1,
                        onClick = {
                            updateCfg {
                                if (it.exactTotalCombo >= 1) it.copy(exactTotalCombo = -1)
                                else it.copy(exactTotalCombo = 6, minTotalCombo = 0, maxTotalCombo = -1)
                            }
                        }
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.combo_type_odd),
                        selected = cfg.comboParity == ComboParity.ODD,
                        onClick = { updateCfg { it.copy(comboParity = if (it.comboParity == ComboParity.ODD) ComboParity.ANY else ComboParity.ODD, exactTotalCombo = -1) } }
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.combo_type_even),
                        selected = cfg.comboParity == ComboParity.EVEN,
                        onClick = { updateCfg { it.copy(comboParity = if (it.comboParity == ComboParity.EVEN) ComboParity.ANY else ComboParity.EVEN, exactTotalCombo = -1) } }
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.combo_type_zero),
                        selected = cfg.exactTotalCombo == 0,
                        onClick = {
                            updateCfg {
                                if (it.exactTotalCombo == 0) it.copy(exactTotalCombo = -1)
                                else it.copy(exactTotalCombo = 0, minTotalCombo = 0, maxTotalCombo = -1, comboParity = ComboParity.ANY)
                            }
                        }
                    )
                }
                if (cfg.minTotalCombo > 0 && cfg.exactTotalCombo < 0) {
                    NumericStepperRow(
                        label = stringResource(R.string.pad_min_combo_label),
                        valueText = "≥${cfg.minTotalCombo}C",
                        onMinus = { updateCfg { it.copy(minTotalCombo = (it.minTotalCombo - 1).coerceIn(0, 15)) } },
                        onPlus = {
                            updateCfg {
                                val nxt = (it.minTotalCombo + 1).coerceIn(1, 15)
                                val adjMax = if (it.maxTotalCombo in 0 until nxt) -1 else it.maxTotalCombo
                                it.copy(minTotalCombo = nxt, maxTotalCombo = adjMax)
                            }
                        }
                    )
                }
                if (cfg.exactTotalCombo >= 1) {
                    NumericStepperRow(
                        label = stringResource(R.string.pad_exact_combo_label),
                        valueText = "=${cfg.exactTotalCombo}C",
                        onMinus = { updateCfg { it.copy(exactTotalCombo = (it.exactTotalCombo - 1).coerceIn(1, 15)) } },
                        onPlus = { updateCfg { it.copy(exactTotalCombo = (it.exactTotalCombo + 1).coerceIn(1, 15)) } }
                    )
                }
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    listOf(
                        -1 to stringResource(R.string.pad0_combo_any),
                        5 to "≤5C",
                        7 to "≤7C",
                        9 to "≤9C"
                    ).forEach { (mc, lbl) ->
                        CompactChoicePill(
                            label = lbl,
                            selected = cfg.maxTotalCombo == mc,
                            onClick = {
                                updateCfg {
                                    val adjMin = if (mc >= 0 && it.minTotalCombo > mc) 0 else it.minTotalCombo
                                    it.copy(
                                        maxTotalCombo = mc,
                                        minTotalCombo = adjMin,
                                        exactTotalCombo = if (mc >= 0) -1 else it.exactTotalCombo
                                    )
                                }
                            }
                        )
                    }
                    CompactChoicePill(
                        label = stringResource(R.string.pad_sw_no_cascade),
                        selected = cfg.disableCascades,
                        onClick = { updateCfg { it.copy(disableCascades = !it.disableCascades) } }
                    )
                }
                if (cfg.maxTotalCombo >= 0) {
                    NumericStepperRow(
                        label = stringResource(R.string.pad_max_combo_label),
                        valueText = "≤${cfg.maxTotalCombo}C",
                        onMinus = {
                            updateCfg {
                                val nxt = (it.maxTotalCombo - 1).coerceIn(1, 15)
                                val adjMin = if (it.minTotalCombo > nxt) 0 else it.minTotalCombo
                                it.copy(maxTotalCombo = nxt, minTotalCombo = adjMin)
                            }
                        },
                        onPlus = { updateCfg { it.copy(maxTotalCombo = (it.maxTotalCombo + 1).coerceIn(1, 15)) } }
                    )
                }
            }
        }

        // ==================== Drawer ②: 属性与珠数 (Teal) ====================
        val customMatrixCount = (0..5).count { e -> cfg.elementRules.getOrElse(e) { ElementRule() } != ElementRule() }
        val card2Summary = buildList {
            if (cfg.minDistinctElements in 2..6) add("≥${cfg.minDistinctElements}色")
            val reqCnt = Integer.bitCount(cfg.requiredFirstWaveElementsMask and 0x3F)
            if (reqCnt > 0) add("${reqCnt}必含")
            val unmCnt = Integer.bitCount(cfg.unmatchableElementsMask and 0x3F)
            if (unmCnt > 0) add("${unmCnt}禁消色")
            if (customMatrixCount > 0) add("矩阵$customMatrixCount")
        }.joinToString(" · ").ifEmpty { stringResource(R.string.ov_card_none_set) }
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.unified_group_elem_count),
            accentColor = DrawerAccentColors.Teal,
            summaryText = card2Summary,
            highlighted = cfg.minDistinctElements >= 2 || cfg.requiredFirstWaveElementsMask != 0 || cfg.unmatchableElementsMask != 0 || customMatrixCount > 0,
            initialExpanded = true,
            onHelp = {
                onShowHelp(
                    ctx.getString(if (isClassic) R.string.help_pad_classic_elem_matrix_title else R.string.help_pad0_elem_matrix_title),
                    ctx.getString(if (isClassic) R.string.help_pad_classic_elem_matrix_body else R.string.help_pad0_elem_matrix_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    text = stringResource(R.string.elem_min_distinct_label),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    listOf(0, 2, 3, 4, 5, 6).forEach { cnt ->
                        CompactChoicePill(
                            label = if (cnt == 0) stringResource(R.string.pad0_combo_any) else "≥${cnt}",
                            selected = cfg.minDistinctElements == cnt,
                            onClick = { updateCfg { it.copy(minDistinctElements = cnt) } },
                            modifier = Modifier.weight(1f)
                        )
                    }
                }
                Text(
                    text = stringResource(R.string.pad_elem_req_first_label),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    for (e in 0..5) {
                        val bit = 1 shl e
                        ElementColorTogglePill(
                            elemIndex = e,
                            selected = (cfg.requiredFirstWaveElementsMask and bit) != 0,
                            onClick = {
                                updateCfg { cur ->
                                    val nextMask = cur.requiredFirstWaveElementsMask xor bit
                                    val nextUnm = if ((nextMask and bit) != 0) cur.unmatchableElementsMask and bit.inv() else cur.unmatchableElementsMask
                                    cur.copy(requiredFirstWaveElementsMask = nextMask, unmatchableElementsMask = nextUnm)
                                }
                            },
                            modifier = Modifier.weight(1f)
                        )
                    }
                }
                Text(
                    text = stringResource(R.string.pad0_unmatchable_label),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    for (e in 0..5) {
                        val bit = 1 shl e
                        ElementColorTogglePill(
                            elemIndex = e,
                            selected = (cfg.unmatchableElementsMask and bit) != 0,
                            onClick = {
                                updateCfg { cur ->
                                    val nextUnm = cur.unmatchableElementsMask xor bit
                                    val nextReq = if ((nextUnm and bit) != 0) cur.requiredFirstWaveElementsMask and bit.inv() else cur.requiredFirstWaveElementsMask
                                    cur.copy(unmatchableElementsMask = nextUnm, requiredFirstWaveElementsMask = nextReq)
                                }
                            },
                            modifier = Modifier.weight(1f)
                        )
                    }
                }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                PadElementRuleMatrixSection(
                    cfg = cfg,
                    onUpdate = { fn -> updateCfg(fn) }
                )
            }
        }

        // ==================== Drawer ③: 觉醒与形态 (Amber) ====================
        val card3Summary = buildList {
            if (cfg.shapeShield.requireSquare3x3Count > 0) add(stringResource(R.string.shape_sq3x3))
            if (isClassic && cfg.padClassicRequireHeartL) add(stringResource(R.string.pad_classic_sw_heart_l))
            if (cfg.pad0RequireHeartColumnFua) add(stringResource(R.string.pad0_sw_heart_fua))
            if (cfg.pad0RequireHeart3x3Sfua) add(stringResource(R.string.pad0_sw_heart_sfua))
            if (isClassic && cfg.shapeShield.requireTCount > 0) add(stringResource(R.string.shape_t))
            if (cfg.shapeShield.requireLCount > 0) add(stringResource(R.string.shape_l))
            if (cfg.crossShield.requiredCount > 0) add(stringResource(R.string.shape_cross))
            if (cfg.pad0PreferLUnlock) add(stringResource(R.string.pad0_sw_l_unlock))
        }.joinToString(" · ").ifEmpty { stringResource(R.string.ov_card_none_set) }
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.pad_card_awakening_shape),
            accentColor = DrawerAccentColors.Amber,
            summaryText = card3Summary,
            highlighted = cfg.shapeShield.requireSquare3x3Count > 0 || (isClassic && cfg.padClassicRequireHeartL) ||
                cfg.pad0RequireHeartColumnFua || cfg.pad0RequireHeart3x3Sfua || cfg.shapeShield.requireLCount > 0 ||
                cfg.shapeShield.requireTCount > 0 || cfg.crossShield.requiredCount > 0,
            initialExpanded = true,
            onHelp = {
                onShowHelp(
                    ctx.getString(if (isClassic) R.string.help_pad_classic_awakening_title else R.string.help_pad0_awakening_title),
                    ctx.getString(if (isClassic) R.string.help_pad_classic_awakening_body else R.string.help_pad0_awakening_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    CompactChoicePill(
                        label = stringResource(R.string.shape_sq3x3),
                        selected = cfg.shapeShield.requireSquare3x3Count > 0,
                        onClick = { updateCfg { it.copy(shapeShield = it.shapeShield.copy(requireSquare3x3Count = if (it.shapeShield.requireSquare3x3Count > 0) 0 else 1)) } }
                    )
                    if (isClassic) {
                        CompactChoicePill(
                            label = stringResource(R.string.pad_classic_sw_heart_l),
                            selected = cfg.padClassicRequireHeartL,
                            onClick = { updateCfg { it.copy(padClassicRequireHeartL = !it.padClassicRequireHeartL) } }
                        )
                    }
                    CompactChoicePill(
                        label = stringResource(R.string.pad0_sw_heart_fua),
                        selected = cfg.pad0RequireHeartColumnFua,
                        onClick = { updateCfg { it.copy(pad0RequireHeartColumnFua = !it.pad0RequireHeartColumnFua) } }
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.pad0_sw_heart_sfua),
                        selected = cfg.pad0RequireHeart3x3Sfua,
                        onClick = { updateCfg { it.copy(pad0RequireHeart3x3Sfua = !it.pad0RequireHeart3x3Sfua) } }
                    )
                    if (isClassic) {
                        CompactChoicePill(
                            label = stringResource(R.string.shape_t),
                            selected = cfg.shapeShield.requireTCount > 0,
                            onClick = { updateCfg { it.copy(shapeShield = it.shapeShield.copy(requireTCount = if (it.shapeShield.requireTCount > 0) 0 else 1)) } }
                        )
                    }
                    CompactChoicePill(
                        label = stringResource(R.string.shape_l),
                        selected = cfg.shapeShield.requireLCount > 0,
                        onClick = { updateCfg { it.copy(shapeShield = it.shapeShield.copy(requireLCount = if (it.shapeShield.requireLCount > 0) 0 else 1)) } }
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.shape_cross),
                        selected = cfg.crossShield.requiredCount > 0,
                        onClick = { updateCfg { it.copy(crossShield = it.crossShield.copy(requiredCount = if (it.crossShield.requiredCount > 0) 0 else 1)) } }
                    )
                }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                CompactSwitchLine(
                    title = stringResource(R.string.pad0_sw_l_unlock),
                    checked = cfg.pad0PreferLUnlock,
                    onCheckedChange = { v -> updateCfg { it.copy(pad0PreferLUnlock = v) } }
                )
                if (isClassic) {
                    CompactSwitchLine(
                        title = stringResource(R.string.pad_classic_sw_cross_superblind),
                        checked = cfg.padClassicCrossClearSuperBlind,
                        onCheckedChange = { v -> updateCfg { it.copy(padClassicCrossClearSuperBlind = v) } }
                    )
                    CompactSwitchLine(
                        title = stringResource(R.string.pad_classic_sw_prioritize_nail),
                        checked = cfg.padClassicPrioritizeNail,
                        onCheckedChange = { v -> updateCfg { it.copy(padClassicPrioritizeNail = v) } }
                    )
                }
            }
        }

        // ==================== Drawer ④: 机关与妨碍 (Crimson) ====================
        val card4Summary = buildList {
            if (cfg.pad0BlindBoardMode != Pad0BlindBoardMode.OFF) add(LocaleHelper.pad0BlindBoardModeLabel(ctx, cfg.pad0BlindBoardMode))
            if (cfg.pad0MustClearBombs) add(stringResource(R.string.pad0_orb_bomb))
            if (cfg.pad0AvoidPoison) add(stringResource(R.string.pad0_sw_avoid_poison))
            if (cfg.pad0RouletteExtractEnabled) add(stringResource(R.string.pad0_brush_roulette))
        }.joinToString(" · ").ifEmpty { stringResource(R.string.ov_card_none_set) }
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.pad_card_hazards_gimmicks),
            accentColor = DrawerAccentColors.Crimson,
            summaryText = card4Summary,
            highlighted = cfg.pad0MustClearBombs || cfg.pad0RouletteExtractEnabled || cfg.pad0BlindBoardMode != Pad0BlindBoardMode.OFF,
            initialExpanded = true,
            onHelp = {
                onShowHelp(
                    ctx.getString(if (isClassic) R.string.help_pad_classic_hazards_title else R.string.help_pad0_hazards_title),
                    ctx.getString(if (isClassic) R.string.help_pad_classic_hazards_body else R.string.help_pad0_hazards_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(
                    text = stringResource(R.string.pad0_blind_mode_label),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    Pad0BlindBoardMode.entries.forEach { mode ->
                        CompactChoicePill(
                            label = LocaleHelper.pad0BlindBoardModeLabel(ctx, mode),
                            selected = cfg.pad0BlindBoardMode == mode,
                            onClick = { updateCfg { it.copy(pad0BlindBoardMode = mode) } }
                        )
                    }
                }
                if (isClassic) {
                    CompactSwitchLine(
                        title = stringResource(R.string.pad_classic_sw_auto_fixed_start),
                        checked = cfg.padClassicAutoFixedStart,
                        onCheckedChange = { v -> updateCfg { it.copy(padClassicAutoFixedStart = v) } }
                    )
                }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                CompactSwitchLine(
                    title = stringResource(R.string.pad0_sw_must_clear_bombs),
                    checked = cfg.pad0MustClearBombs,
                    onCheckedChange = { v -> updateCfg { it.copy(pad0MustClearBombs = v) } }
                )
                CompactSwitchLine(
                    title = stringResource(R.string.pad0_sw_avoid_poison),
                    checked = cfg.pad0AvoidPoison,
                    onCheckedChange = { v -> updateCfg { it.copy(pad0AvoidPoison = v) } }
                )
                CompactSwitchLine(
                    title = stringResource(R.string.pad0_sw_avoid_mortal_poison),
                    checked = cfg.pad0AvoidMortalPoison,
                    onCheckedChange = { v -> updateCfg { it.copy(pad0AvoidMortalPoison = v) } }
                )
                Row(
                    modifier = Modifier.fillMaxWidth().padding(vertical = 2.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    Text(
                        text = stringResource(R.string.pad0_jammer_policy_label),
                        fontSize = 11.5.sp,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    listOf(
                        0 to R.string.pad0_jammer_ignore,
                        1 to R.string.pad0_jammer_soft,
                        2 to R.string.pad0_jammer_hard
                    ).forEach { (pol, res) ->
                        CompactChoicePill(
                            label = stringResource(res),
                            selected = cfg.pad0JammerPolicy == pol,
                            onClick = { updateCfg { it.copy(pad0JammerPolicy = pol) } },
                            modifier = Modifier.weight(1f)
                        )
                    }
                }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                CompactSwitchLine(
                    title = stringResource(R.string.pad0_sw_avoid_roulette),
                    checked = cfg.pad0AvoidRouletteMatches,
                    onCheckedChange = { v -> updateCfg { it.copy(pad0AvoidRouletteMatches = v) } }
                )
                CompactSwitchLine(
                    title = stringResource(R.string.pad0_sw_roulette_extract),
                    checked = cfg.pad0RouletteExtractEnabled,
                    onCheckedChange = { v -> updateCfg { it.copy(pad0RouletteExtractEnabled = v) } }
                )
                if (cfg.pad0RouletteExtractEnabled) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(5.dp)
                    ) {
                        Text(
                            text = stringResource(R.string.pad0_roulette_max_fmt, cfg.pad0MaxRouletteExtracts),
                            fontSize = 11.5.sp,
                            color = MaterialTheme.colorScheme.onSurfaceVariant,
                            modifier = Modifier.weight(1f)
                        )
                        listOf(1, 2, 3).forEach { cnt ->
                            CompactChoicePill(
                                label = stringResource(R.string.goal_unit_orbs, cnt),
                                selected = cfg.pad0MaxRouletteExtracts == cnt,
                                onClick = { updateCfg { it.copy(pad0MaxRouletteExtracts = cnt) } }
                            )
                        }
                    }
                }
            }
        }

        // ==================== Drawer ⑤: 预算与起手 (Blue — Full TOS Parity, Strictly Per-Game) ====================
        val effSteps = if (cfg.useSystemSteps) sysMaxSteps else cfg.maxSteps
        val effBeam = if (cfg.useSystemBeam) settings.beamWidthFor(profile) else cfg.beamWidth
        val diagTag = when {
            cfg.useSystemDiagonal -> stringResource(R.string.diag_follow_system)
            cfg.allowDiagonalMove -> stringResource(R.string.diag_force_on)
            else -> stringResource(R.string.diag_force_off)
        }
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.ov_card_budget_start),
            accentColor = DrawerAccentColors.Blue,
            summaryText = "$effSteps · ${stringResource(R.string.slider_beam)} $effBeam · $diagTag",
            highlighted = !cfg.useSystemSteps || !cfg.useSystemBeam || !cfg.useSystemDiagonal || cfg.startPreset != StartPointPreset.ANY,
            initialExpanded = false,
            onHelp = {
                onShowHelp(
                    ctx.getString(if (isClassic) R.string.help_pad_classic_budget_start_title else R.string.help_pad0_budget_start_title),
                    ctx.getString(if (isClassic) R.string.help_pad_classic_budget_start_body else R.string.help_pad0_budget_start_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Text(
                        text = "${stringResource(R.string.pad_max_steps_label)} · $effSteps",
                        fontSize = 11.5.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    CompactChoicePill(
                        label = stringResource(if (cfg.useSystemSteps) R.string.budget_follow_system else R.string.budget_override_strategy),
                        selected = cfg.useSystemSteps,
                        onClick = { updateCfg { it.copy(useSystemSteps = !it.useSystemSteps) } }
                    )
                }
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                    stepPresets.forEach { st ->
                        CompactChoicePill(
                            label = "$st",
                            selected = !cfg.useSystemSteps && cfg.maxSteps == st,
                            onClick = { updateCfg { it.copy(maxSteps = st, useSystemSteps = false) } },
                            modifier = Modifier.weight(1f)
                        )
                    }
                }
                NumericStepperRow(
                    label = stringResource(R.string.pad_max_steps_label),
                    valueText = "$effSteps",
                    onMinus = { updateCfg { it.copy(maxSteps = (effSteps - 2).coerceIn(8, maxStepsUpper), useSystemSteps = false) } },
                    onPlus = { updateCfg { it.copy(maxSteps = (effSteps + 2).coerceIn(8, maxStepsUpper), useSystemSteps = false) } }
                )

                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween
                ) {
                    Text(
                        text = "${stringResource(R.string.slider_beam)} · $effBeam",
                        fontSize = 11.5.sp,
                        fontWeight = FontWeight.SemiBold,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    CompactChoicePill(
                        label = stringResource(if (cfg.useSystemBeam) R.string.budget_follow_system else R.string.budget_override_strategy),
                        selected = cfg.useSystemBeam,
                        onClick = { updateCfg { it.copy(useSystemBeam = !it.useSystemBeam) } }
                    )
                }
                SlimNativeSlider(
                    value = effBeam.toFloat().coerceIn(40f, 600f),
                    onValueChange = { v ->
                        val stepped = ((v / 20f).toInt() * 20).coerceIn(40, 600)
                        updateCfg { it.copy(beamWidth = stepped, useSystemBeam = false) }
                    },
                    valueRange = 40f..600f
                )

                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Text(
                    text = stringResource(R.string.diag_move_strategy_label),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Row(horizontalArrangement = Arrangement.spacedBy(5.dp), modifier = Modifier.fillMaxWidth()) {
                    CompactChoicePill(
                        label = stringResource(R.string.diag_follow_system),
                        selected = cfg.useSystemDiagonal,
                        onClick = { updateCfg { it.copy(useSystemDiagonal = true) } },
                        modifier = Modifier.weight(1f)
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.diag_force_on),
                        selected = !cfg.useSystemDiagonal && cfg.allowDiagonalMove,
                        onClick = { updateCfg { it.copy(useSystemDiagonal = false, allowDiagonalMove = true) } },
                        modifier = Modifier.weight(1f)
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.diag_force_off),
                        selected = !cfg.useSystemDiagonal && !cfg.allowDiagonalMove,
                        onClick = { updateCfg { it.copy(useSystemDiagonal = false, allowDiagonalMove = false) } },
                        modifier = Modifier.weight(1f)
                    )
                }

                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Text(
                    text = stringResource(R.string.section_start_char),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(5.dp)) {
                    listOf(
                        StartPointPreset.ANY to R.string.start_any,
                        StartPointPreset.BOTTOM_LEFT to R.string.start_bl,
                        StartPointPreset.BOTTOM_RIGHT to R.string.start_br
                    ).forEach { (sp, res) ->
                        CompactChoicePill(
                            label = stringResource(res),
                            selected = cfg.startPreset == sp,
                            onClick = { updateCfg { it.copy(startPreset = sp) } },
                            modifier = Modifier.weight(1f)
                        )
                    }
                }
            }
        }

        // ==================== Drawer ⑥: 预设与棋盘 (Purple — Parallels TOS 队长与特性) ====================
        val specLabel = when (activeBoardSpec) {
            Pad0BoardSpec.AUTO -> stringResource(R.string.pad0_spec_auto)
            Pad0BoardSpec.GRID_6X5 -> stringResource(R.string.pad0_spec_6x5)
            Pad0BoardSpec.GRID_7X6 -> stringResource(R.string.pad0_spec_7x6)
            Pad0BoardSpec.GRID_5X4 -> stringResource(R.string.pad0_spec_5x4)
        }
        val card6Summary = buildList {
            add(specLabel)
            add(preset.name)
            if (cfg.forceSplitThree) add(stringResource(R.string.pad_sw_split_three))
            if (cfg.firstWaveOnlyScoring) add(stringResource(R.string.pad_sw_first_wave_only))
        }.joinToString(" · ")
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.pad_card_preset_traits),
            accentColor = DrawerAccentColors.Purple,
            summaryText = card6Summary,
            highlighted = activeBoardSpec != Pad0BoardSpec.AUTO || cfg.forceSplitThree || cfg.firstWaveOnlyScoring || cfg.fourPlusPolicy != FourPlusPolicy.MAX_COMBO,
            initialExpanded = true,
            onHelp = {
                onShowHelp(
                    ctx.getString(if (isClassic) R.string.help_pad_classic_preset_traits_title else R.string.help_pad0_preset_traits_title),
                    ctx.getString(if (isClassic) R.string.help_pad_classic_preset_traits_body else R.string.help_pad0_preset_traits_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(
                    text = stringResource(R.string.pad0_board_spec_label),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    listOf(
                        Pad0BoardSpec.AUTO to R.string.pad0_spec_auto,
                        Pad0BoardSpec.GRID_6X5 to R.string.pad0_spec_6x5,
                        Pad0BoardSpec.GRID_7X6 to R.string.pad0_spec_7x6,
                        Pad0BoardSpec.GRID_5X4 to R.string.pad0_spec_5x4
                    ).forEach { (spec, resId) ->
                        CompactChoicePill(
                            label = stringResource(resId),
                            selected = activeBoardSpec == spec,
                            onClick = {
                                onUpdateSettings {
                                    if (isClassic) it.copy(padClassicBoardSpec = spec) else it.copy(pad0BoardSpec = spec)
                                }
                            },
                            modifier = Modifier.weight(1f)
                        )
                    }
                }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Text(
                    text = stringResource(R.string.pad_presets_label),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    gamePresets.forEach { rec ->
                        CompactChoicePill(
                            label = rec.preset.name,
                            selected = rec.preset.id == preset.id,
                            onClick = {
                                onUpdateSettings {
                                    if (isClassic) it.copy(padClassicActivePresetId = rec.preset.id)
                                    else it.copy(pad0ActivePresetId = rec.preset.id)
                                }
                            }
                        )
                    }
                }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                Text(
                    text = stringResource(R.string.pad_traits_label),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                CompactSwitchLine(
                    title = stringResource(R.string.pad_sw_split_three),
                    checked = cfg.forceSplitThree,
                    onCheckedChange = { v -> updateCfg { it.copy(forceSplitThree = v) } }
                )
                CompactSwitchLine(
                    title = stringResource(R.string.pad_sw_first_wave_only),
                    checked = cfg.firstWaveOnlyScoring,
                    onCheckedChange = { v -> updateCfg { it.copy(firstWaveOnlyScoring = v) } }
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    listOf(
                        FourPlusPolicy.MAX_COMBO to R.string.pad_four_plus_combo,
                        FourPlusPolicy.MAX_ORBS to R.string.pad_four_plus_orbs,
                        FourPlusPolicy.SINGLE_GROUP to R.string.pad_four_plus_single
                    ).forEach { (fp, res) ->
                        CompactChoicePill(
                            label = stringResource(res),
                            selected = cfg.fourPlusPolicy == fp,
                            onClick = { updateCfg { it.copy(fourPlusPolicy = fp) } },
                            modifier = Modifier.weight(1f)
                        )
                    }
                }
            }
        }

        Spacer(Modifier.height(6.dp))
    }
}

/**
 * Classic Puzzle & Dragons 6-Slot Active Skill Automation Tab (Slots 1..6: Leader + 4 Subs + Helper!).
 * 100% compact drawer aesthetic & (?) help parity.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun PadClassicActiveSkillTab(
    settings: AppSettings,
    onUpdateSettings: ((AppSettings) -> AppSettings) -> Unit,
    onShowHelp: (String, String) -> Unit
) {
    val ctx = LocalContext.current
    val skCfg = settings.padClassicSkillConfig
    val enabledSlotsCount = skCfg.slots.count { it.enabled }

    fun updateSkillCfg(transform: (PadClassicActiveSkillConfig) -> PadClassicActiveSkillConfig) {
        onUpdateSettings { it.copy(padClassicSkillConfig = transform(it.padClassicSkillConfig)) }
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 8.dp, vertical = 5.dp),
        verticalArrangement = Arrangement.spacedBy(5.dp)
    ) {
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.pad0_sec_skill_global),
            accentColor = DrawerAccentColors.Purple,
            summaryText = if (skCfg.autoCastEnabled) "$enabledSlotsCount/6" else stringResource(R.string.ov_card_none_set),
            highlighted = skCfg.autoCastEnabled,
            initialExpanded = true,
            onHelp = {
                onShowHelp(
                    ctx.getString(R.string.help_pad_classic_skills_title),
                    ctx.getString(R.string.help_pad_classic_skills_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                CompactSwitchLine(
                    title = stringResource(R.string.pad0_sw_auto_skill),
                    checked = skCfg.autoCastEnabled,
                    onCheckedChange = { v -> updateSkillCfg { it.copy(autoCastEnabled = v) } }
                )
                CompactSwitchLine(
                    title = stringResource(R.string.pad0_sw_skill_confirm),
                    checked = skCfg.autoTapConfirmDialog,
                    onCheckedChange = { v -> updateSkillCfg { it.copy(autoTapConfirmDialog = v) } }
                )
                Text(
                    text = stringResource(R.string.pad0_skill_settle_fmt, skCfg.postCastSettleDelayMs.toInt()),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.Medium,
                    color = MaterialTheme.colorScheme.onSurface
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    listOf(650L, 1050L, 1300L, 1700L).forEach { ms ->
                        CompactChoicePill(
                            label = "${ms}ms",
                            selected = skCfg.postCastSettleDelayMs == ms,
                            onClick = { updateSkillCfg { it.copy(postCastSettleDelayMs = ms) } }
                        )
                    }
                }
                HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant)
                val curWave = settings.currentWaveFor(GameProfile.PAD_CLASSIC)
                NumericStepperRow(
                    label = stringResource(R.string.pad_current_wave_label),
                    valueText = "W$curWave",
                    onMinus = { onUpdateSettings { it.withCurrentWaveFor(GameProfile.PAD_CLASSIC, (curWave - 1).coerceIn(1, 20)) } },
                    onPlus = { onUpdateSettings { it.withCurrentWaveFor(GameProfile.PAD_CLASSIC, (curWave + 1).coerceIn(1, 20)) } }
                )
            }
        }

        // Card 2 (Indigo): 1-6 号位技能触发规则
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.pad_classic_sec_skill_slots),
            accentColor = DrawerAccentColors.Indigo,
            summaryText = "$enabledSlotsCount/6",
            highlighted = enabledSlotsCount > 0,
            initialExpanded = true,
            onHelp = {
                onShowHelp(
                    ctx.getString(R.string.help_pad_classic_skills_title),
                    ctx.getString(R.string.help_pad_classic_skills_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                val slots = if (skCfg.slots.size == 6) skCfg.slots else (1..6).map { idx ->
                    skCfg.slots.firstOrNull { it.slotIndex == idx } ?: Pad0SkillSlotRule(slotIndex = idx)
                }
                slots.forEachIndexed { idx, slot ->
                    fun updateSlot(transform: (Pad0SkillSlotRule) -> Pad0SkillSlotRule) {
                        updateSkillCfg { prev ->
                            val next = (if (prev.slots.size == 6) prev.slots else (1..6).map { sIdx ->
                                prev.slots.firstOrNull { it.slotIndex == sIdx } ?: Pad0SkillSlotRule(slotIndex = sIdx)
                            }).toMutableList()
                            next[idx] = transform(next[idx])
                            prev.copy(slots = next)
                        }
                    }

                    val roleTag = when (slot.slotIndex) {
                        1 -> stringResource(R.string.pad_classic_slot_leader)
                        6 -> stringResource(R.string.pad_classic_slot_helper)
                        else -> stringResource(R.string.pad0_slot_title_fmt, slot.slotIndex)
                    }

                    Surface(
                        shape = RoundedCornerShape(8.dp),
                        color = if (slot.enabled) MaterialTheme.colorScheme.secondaryContainer.copy(alpha = 0.45f)
                        else MaterialTheme.colorScheme.surfaceContainerHigh,
                        modifier = Modifier.fillMaxWidth()
                    ) {
                        Column(
                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 6.dp),
                            verticalArrangement = Arrangement.spacedBy(5.dp)
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically,
                                horizontalArrangement = Arrangement.spacedBy(6.dp)
                            ) {
                                Text(
                                    text = roleTag,
                                    fontSize = 12.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = MaterialTheme.colorScheme.onSurface
                                )
                                CompactChoicePill(
                                    label = stringResource(R.string.pad0_slot_order_fmt, slot.castOrder),
                                    selected = slot.enabled,
                                    onClick = { updateSlot { it.copy(castOrder = (it.castOrder % 6) + 1) } }
                                )
                                Spacer(Modifier.weight(1f))
                                CompactChoicePill(
                                    label = stringResource(if (slot.enabled) R.string.pad_slot_enabled else R.string.pad_slot_disabled),
                                    selected = slot.enabled,
                                    onClick = {
                                        updateSlot {
                                            val nextEn = !it.enabled
                                            val nextTrig = if (nextEn && it.triggerType == Pad0SkillTriggerType.NONE) {
                                                Pad0SkillTriggerType.EVERY_TURN_LOOP
                                            } else it.triggerType
                                            it.copy(enabled = nextEn, triggerType = nextTrig)
                                        }
                                    }
                                )
                            }
                            if (slot.enabled) {
                                FlowRow(
                                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                                    verticalArrangement = Arrangement.spacedBy(4.dp)
                                ) {
                                    listOf(
                                        Pad0SkillTriggerType.EVERY_TURN_LOOP to R.string.pad0_trig_loop,
                                        Pad0SkillTriggerType.MISSING_ELEMENT to R.string.pad0_trig_missing_elem,
                                        Pad0SkillTriggerType.MISSING_HEART to R.string.pad0_trig_missing_heart,
                                        Pad0SkillTriggerType.HAZARD_PRESENT to R.string.pad0_trig_hazard,
                                        Pad0SkillTriggerType.SPECIFIC_WAVE to R.string.pad0_trig_wave
                                    ).forEach { (tt, resId) ->
                                        CompactChoicePill(
                                            label = stringResource(resId),
                                            selected = slot.triggerType == tt,
                                            onClick = { updateSlot { it.copy(triggerType = tt) } }
                                        )
                                    }
                                }
                                when (slot.triggerType) {
                                    Pad0SkillTriggerType.MISSING_ELEMENT -> {
                                        Row(
                                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                                            verticalAlignment = Alignment.CenterVertically
                                        ) {
                                            for (e in 0..4) {
                                                CompactChoicePill(
                                                    label = LocaleHelper.elementLabel(ctx, e),
                                                    selected = slot.targetElement == e,
                                                    onClick = { updateSlot { it.copy(targetElement = e) } }
                                                )
                                            }
                                            CompactChoicePill(
                                                label = "<${slot.minOrbThreshold}粒",
                                                selected = true,
                                                onClick = {
                                                    val nextT = when (slot.minOrbThreshold) {
                                                        3 -> 6
                                                        6 -> 9
                                                        9 -> 12
                                                        else -> 3
                                                    }
                                                    updateSlot { it.copy(minOrbThreshold = nextT) }
                                                }
                                            )
                                        }
                                    }
                                    Pad0SkillTriggerType.MISSING_HEART -> {
                                        Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                            listOf(3, 5, 6, 9).forEach { thr ->
                                                CompactChoicePill(
                                                    label = "心<$thr",
                                                    selected = slot.minOrbThreshold == thr,
                                                    onClick = { updateSlot { it.copy(minOrbThreshold = thr) } }
                                                )
                                            }
                                        }
                                    }
                                    Pad0SkillTriggerType.HAZARD_PRESENT -> {
                                        FlowRow(
                                            horizontalArrangement = Arrangement.spacedBy(4.dp),
                                            verticalArrangement = Arrangement.spacedBy(4.dp)
                                        ) {
                                            listOf(
                                                Pad0HazardTriggerKind.ANY_HAZARD to R.string.pad0_haz_any,
                                                Pad0HazardTriggerKind.BOMB to R.string.pad0_haz_bomb,
                                                Pad0HazardTriggerKind.POISON to R.string.pad0_haz_poison,
                                                Pad0HazardTriggerKind.JAMMER to R.string.pad0_haz_jammer,
                                                Pad0HazardTriggerKind.LOCKED to R.string.pad0_haz_locked,
                                                Pad0HazardTriggerKind.BLIND to R.string.pad0_haz_blind,
                                                Pad0HazardTriggerKind.TAPE to R.string.pad0_haz_tape
                                            ).forEach { (hk, res) ->
                                                CompactChoicePill(
                                                    label = stringResource(res),
                                                    selected = slot.hazardKind == hk,
                                                    onClick = { updateSlot { it.copy(hazardKind = hk) } }
                                                )
                                            }
                                        }
                                    }
                                    Pad0SkillTriggerType.SPECIFIC_WAVE -> {
                                        Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                            listOf(1, 2, 3, 4, 5).forEach { w ->
                                                CompactChoicePill(
                                                    label = "W$w",
                                                    selected = slot.targetWave == w,
                                                    onClick = { updateSlot { it.copy(targetWave = w) } }
                                                )
                                            }
                                        }
                                    }
                                    else -> Unit
                                }
                            }
                        }
                    }
                }
            }
        }
        Spacer(Modifier.height(6.dp))
    }
}

/**
 * Full TOS-parity 5-column Single-Color Rule Matrix shared by Classic P&D and P&D 0 Launch App tabs
 * (1:1 parity with `OverlayTuningDrawerController.addPadElementRuleMatrix`).
 *
 * Columns:
 *   属性 | 形态 (19 choices incl. 全消 & 首次全消) | 优先 (正常/优先/留底≥1/保留) | 时机 (任意/首消/叠珠/禁消) | 条件▾
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun PadElementRuleMatrixSection(
    cfg: RuleConfig,
    onUpdate: ((RuleConfig) -> RuleConfig) -> Unit
) {
    val ctx = LocalContext.current
    var inlineShapeElemIdx by remember { mutableStateOf<Int?>(null) }
    var inlineCondElemIdx by remember { mutableStateOf<Int?>(null) }
    val customMatrixCount = remember(cfg.elementRules) {
        (0..5).count { e -> cfg.elementRules.getOrElse(e) { ElementRule() } != ElementRule() }
    }
    val padShapeChoices: List<Pair<TargetShape, Boolean>> = remember {
        listOf(
            TargetShape.ANY to false,
            TargetShape.SPLIT_3 to false,
            TargetShape.COUNT_4 to false,
            TargetShape.COUNT_5 to false,
            TargetShape.COUNT_6 to false,
            TargetShape.COUNT_7 to false,
            TargetShape.COUNT_8 to false,
            TargetShape.COUNT_9 to false,
            TargetShape.ROW to false,
            TargetShape.COLUMN to false,
            TargetShape.CROSS to false,
            TargetShape.L_SHAPE to false,
            TargetShape.T_SHAPE to false,
            TargetShape.SQUARE_2X2 to false,
            TargetShape.SQUARE_3X3 to false,
            TargetShape.CONNECT_10 to false,
            TargetShape.CONNECT_12 to false,
            TargetShape.CLEAR_ALL to false,
            TargetShape.CLEAR_ALL to true
        )
    }

    Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(6.dp)
        ) {
            Text(
                text = stringResource(R.string.pad_classic_matrix_title),
                fontSize = 11.5.sp,
                fontWeight = FontWeight.SemiBold,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.weight(1f)
            )
            Surface(
                onClick = {
                    if (customMatrixCount > 0) {
                        inlineShapeElemIdx = null
                        inlineCondElemIdx = null
                        onUpdate { cur -> cur.copy(elementRules = List(6) { ElementRule() }) }
                        Toast.makeText(ctx, ctx.getString(R.string.toast_matrix_reset), Toast.LENGTH_SHORT).show()
                    }
                },
                enabled = customMatrixCount > 0,
                shape = RoundedCornerShape(7.dp),
                color = MaterialTheme.colorScheme.surfaceContainerLow,
                border = BorderStroke(1.dp, MaterialTheme.colorScheme.outlineVariant)
            ) {
                Row(
                    verticalAlignment = Alignment.CenterVertically,
                    modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp)
                ) {
                    Icon(Icons.Outlined.RestartAlt, contentDescription = null, modifier = Modifier.size(13.dp))
                    Spacer(Modifier.width(3.dp))
                    Text(
                        text = stringResource(R.string.btn_reset_matrix),
                        fontSize = 11.sp,
                        lineHeight = 14.sp,
                        maxLines = 1,
                        fontWeight = FontWeight.Medium
                    )
                }
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(4.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            PadMatrixHdr(stringResource(R.string.col_hdr_elem), Modifier.width(30.dp))
            PadMatrixHdr(stringResource(R.string.col_hdr_shape), Modifier.weight(1.08f))
            PadMatrixHdr(stringResource(R.string.col_hdr_priority), Modifier.weight(0.95f))
            PadMatrixHdr(stringResource(R.string.col_hdr_timing), Modifier.weight(0.95f))
            PadMatrixHdr(stringResource(R.string.col_hdr_cond), Modifier.weight(1.02f))
        }

        for (e in 0 until 6) {
            val er = cfg.elementRules.getOrElse(e) { ElementRule() }
            val dispShapeLabel = when {
                er.clearAllFirstWave -> stringResource(R.string.shape_clear_all_first_wave)
                er.targetShape == TargetShape.CLEAR_ALL -> stringResource(R.string.shape_all)
                else -> LocaleHelper.targetShapeLabel(ctx, er.targetShape)
            }
            val shapeSelected = er.clearAllFirstWave || er.targetShape != TargetShape.ANY
            val condParts = buildList {
                if (er.minMatchCount != 3) add(ctx.getString(R.string.min_match_fmt, er.minMatchCount))
                when {
                    er.exactFirstWaveOrbs >= 0 -> add("=${er.exactFirstWaveOrbs}")
                    er.maxTotalOrbs >= 0 -> add("≤${er.maxTotalOrbs}")
                    er.minTotalOrbs > 0 || er.minFirstWaveOrbs > 0 -> add("≥${maxOf(er.minTotalOrbs, er.minFirstWaveOrbs)}")
                }
                if (er.minFirstWaveCombos > 0) add("≥${er.minFirstWaveCombos}组")
                if (er.requireEnchanted) add("+")
            }
            val condSummary = if (condParts.isEmpty()) ctx.getString(R.string.min_match_fmt, 3) else condParts.joinToString("·")
            val hasCustomCond = condParts.isNotEmpty()
            val badgeColor = Color(LocaleHelper.elementBadgeArgb(e))
            val isShapeOpen = inlineShapeElemIdx == e
            val isCondOpen = inlineCondElemIdx == e

            fun commitRule(updated: ElementRule) {
                onUpdate { cur ->
                    cur.copy(elementRules = cur.elementRules.toMutableList().also { it[e] = updated })
                }
            }

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(4.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                Surface(
                    shape = RoundedCornerShape(8.dp),
                    color = badgeColor,
                    modifier = Modifier.width(30.dp).height(27.dp)
                ) {
                    Box(contentAlignment = Alignment.Center) {
                        Text(
                            text = LocaleHelper.elementLabel(ctx, e),
                            color = Color.White,
                            fontSize = 11.5.sp,
                            lineHeight = 14.sp,
                            maxLines = 1,
                            fontWeight = FontWeight.Bold
                        )
                    }
                }
                CompactChoicePill(
                    label = dispShapeLabel,
                    selected = shapeSelected || isShapeOpen,
                    onClick = {
                        inlineCondElemIdx = null
                        inlineShapeElemIdx = if (isShapeOpen) null else e
                    },
                    modifier = Modifier.weight(1.08f)
                )
                CompactChoicePill(
                    label = LocaleHelper.elementPriorityLabel(ctx, er.priority),
                    selected = er.priority != ElementPriority.NORMAL,
                    onClick = {
                        val nxt = when (er.priority) {
                            ElementPriority.NORMAL -> ElementPriority.HIGH
                            ElementPriority.HIGH -> ElementPriority.KEEP_AT_LEAST_ONE
                            ElementPriority.KEEP_AT_LEAST_ONE -> ElementPriority.RESERVE
                            ElementPriority.RESERVE -> ElementPriority.NORMAL
                        }
                        commitRule(er.copy(priority = nxt))
                    },
                    modifier = Modifier.weight(0.95f)
                )
                CompactChoicePill(
                    label = LocaleHelper.matchTimingLabel(ctx, er.timing),
                    selected = er.timing != MatchTiming.ANY,
                    onClick = {
                        val nxt = when (er.timing) {
                            MatchTiming.ANY -> MatchTiming.MUST_FIRST_WAVE
                            MatchTiming.MUST_FIRST_WAVE -> MatchTiming.FORBID_FIRST_WAVE_ALLOW_CASCADE
                            MatchTiming.FORBID_FIRST_WAVE_ALLOW_CASCADE -> MatchTiming.FORBID_ALL
                            MatchTiming.FORBID_ALL -> MatchTiming.ANY
                        }
                        commitRule(er.copy(timing = nxt))
                    },
                    modifier = Modifier.weight(0.95f)
                )
                CompactChoicePill(
                    label = "$condSummary▾",
                    selected = hasCustomCond || isCondOpen,
                    onClick = {
                        inlineShapeElemIdx = null
                        inlineCondElemIdx = if (isCondOpen) null else e
                    },
                    modifier = Modifier.weight(1.02f)
                )
            }

            // Inline 19-Shape Picker (incl. 全消 & 首次全消)
            AnimatedVisibility(visible = isShapeOpen) {
                Surface(
                    shape = RoundedCornerShape(10.dp),
                    color = MaterialTheme.colorScheme.surfaceContainerLow,
                    border = BorderStroke(1.dp, badgeColor.copy(alpha = 0.65f)),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(
                        modifier = Modifier.padding(8.dp),
                        verticalArrangement = Arrangement.spacedBy(5.dp)
                    ) {
                        Text(
                            text = stringResource(R.string.matrix_shape_picker_title, LocaleHelper.elementLabel(ctx, e)),
                            fontSize = 11.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = badgeColor
                        )
                        FlowRow(
                            horizontalArrangement = Arrangement.spacedBy(5.dp),
                            verticalArrangement = Arrangement.spacedBy(5.dp)
                        ) {
                            padShapeChoices.forEach { (sh, firstWaveOnly) ->
                                val choiceLbl = when {
                                    firstWaveOnly -> stringResource(R.string.shape_clear_all_first_wave)
                                    sh == TargetShape.CLEAR_ALL -> stringResource(R.string.shape_all)
                                    else -> LocaleHelper.targetShapeLabel(ctx, sh)
                                }
                                val isCur = if (sh == TargetShape.CLEAR_ALL) {
                                    er.targetShape == TargetShape.CLEAR_ALL && er.clearAllFirstWave == firstWaveOnly
                                } else {
                                    !er.clearAllFirstWave && er.targetShape == sh
                                }
                                CompactChoicePill(
                                    label = choiceLbl,
                                    selected = isCur,
                                    onClick = {
                                        commitRule(er.copy(targetShape = sh, clearAllFirstWave = firstWaveOnly))
                                        inlineShapeElemIdx = null
                                    }
                                )
                            }
                        }
                    }
                }
            }

            // Inline Advanced Condition Micro-Panel
            AnimatedVisibility(visible = isCondOpen) {
                val curThreshMode = when {
                    er.exactFirstWaveOrbs >= 0 -> 2
                    er.maxTotalOrbs >= 0 -> 3
                    er.minTotalOrbs > 0 || er.minFirstWaveOrbs > 0 -> 1
                    else -> 0
                }
                val curThreshNum = when (curThreshMode) {
                    1 -> maxOf(er.minTotalOrbs, er.minFirstWaveOrbs).coerceIn(1, 30)
                    2 -> er.exactFirstWaveOrbs.coerceIn(1, 30)
                    3 -> er.maxTotalOrbs.coerceIn(0, 30)
                    else -> 6
                }
                Surface(
                    shape = RoundedCornerShape(10.dp),
                    color = MaterialTheme.colorScheme.surfaceContainerLow,
                    border = BorderStroke(1.dp, badgeColor.copy(alpha = 0.65f)),
                    modifier = Modifier.fillMaxWidth()
                ) {
                    Column(
                        modifier = Modifier.padding(8.dp),
                        verticalArrangement = Arrangement.spacedBy(6.dp)
                    ) {
                        Text(
                            text = stringResource(R.string.matrix_cond_title, LocaleHelper.elementLabel(ctx, e)),
                            fontSize = 11.sp,
                            fontWeight = FontWeight.SemiBold,
                            color = badgeColor
                        )
                        Text(stringResource(R.string.matrix_cond_min_match), fontSize = 10.5.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                            for (m in 2..5) {
                                CompactChoicePill(
                                    label = stringResource(R.string.min_match_fmt, m),
                                    selected = er.minMatchCount == m,
                                    onClick = { commitRule(er.copy(minMatchCount = m)) },
                                    modifier = Modifier.weight(1f)
                                )
                            }
                        }
                        Text(stringResource(R.string.matrix_cond_orb_thresh), fontSize = 10.5.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                            listOf(
                                0 to stringResource(R.string.matrix_cond_any),
                                1 to stringResource(R.string.matrix_cond_min_orbs_fmt, curThreshNum),
                                2 to stringResource(R.string.matrix_cond_exact_orbs_fmt, curThreshNum),
                                3 to stringResource(R.string.matrix_cond_max_orbs_fmt, curThreshNum)
                            ).forEach { (modeIdx, mLbl) ->
                                CompactChoicePill(
                                    label = mLbl,
                                    selected = curThreshMode == modeIdx,
                                    onClick = {
                                        val n = curThreshNum.coerceIn(if (modeIdx == 3) 0 else 1, 30)
                                        commitRule(
                                            er.copy(
                                                minFirstWaveOrbs = if (modeIdx == 1) n.coerceAtMost(15) else 0,
                                                minTotalOrbs = if (modeIdx == 1) n else 0,
                                                exactFirstWaveOrbs = if (modeIdx == 2) n else -1,
                                                maxTotalOrbs = if (modeIdx == 3) n else -1
                                            )
                                        )
                                    },
                                    modifier = Modifier.weight(1f)
                                )
                            }
                        }
                        if (curThreshMode != 0) {
                            NumericStepperRow(
                                label = stringResource(R.string.matrix_cond_orb_thresh),
                                valueText = "$curThreshNum ${stringResource(R.string.unit_orbs)}",
                                onMinus = {
                                    val nextN = (curThreshNum - 1).coerceIn(if (curThreshMode == 3) 0 else 1, 30)
                                    commitRule(
                                        er.copy(
                                            minFirstWaveOrbs = if (curThreshMode == 1) nextN.coerceAtMost(15) else 0,
                                            minTotalOrbs = if (curThreshMode == 1) nextN else 0,
                                            exactFirstWaveOrbs = if (curThreshMode == 2) nextN else -1,
                                            maxTotalOrbs = if (curThreshMode == 3) nextN else -1
                                        )
                                    )
                                },
                                onPlus = {
                                    val nextN = (curThreshNum + 1).coerceIn(1, 30)
                                    commitRule(
                                        er.copy(
                                            minFirstWaveOrbs = if (curThreshMode == 1) nextN.coerceAtMost(15) else 0,
                                            minTotalOrbs = if (curThreshMode == 1) nextN else 0,
                                            exactFirstWaveOrbs = if (curThreshMode == 2) nextN else -1,
                                            maxTotalOrbs = if (curThreshMode == 3) nextN else -1
                                        )
                                    )
                                }
                            )
                        }
                        Text(stringResource(R.string.matrix_cond_w1_groups), fontSize = 10.5.sp, color = MaterialTheme.colorScheme.onSurfaceVariant)
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                            for (g in 0..3) {
                                CompactChoicePill(
                                    label = if (g == 0) stringResource(R.string.matrix_cond_any) else stringResource(R.string.matrix_cond_groups_fmt, g),
                                    selected = er.minFirstWaveCombos == g,
                                    onClick = { commitRule(er.copy(minFirstWaveCombos = g)) },
                                    modifier = Modifier.weight(1f)
                                )
                            }
                        }
                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                            CompactChoicePill(
                                label = stringResource(R.string.shape_clear_all_first_wave),
                                selected = er.clearAllFirstWave,
                                onClick = {
                                    val nextFw = !er.clearAllFirstWave
                                    commitRule(
                                        er.copy(
                                            clearAllFirstWave = nextFw,
                                            targetShape = if (nextFw) TargetShape.CLEAR_ALL else if (er.targetShape == TargetShape.CLEAR_ALL) TargetShape.ANY else er.targetShape
                                        )
                                    )
                                },
                                modifier = Modifier.weight(1f)
                            )
                            CompactChoicePill(
                                label = stringResource(R.string.matrix_cond_req_ench),
                                selected = er.requireEnchanted,
                                onClick = { commitRule(er.copy(requireEnchanted = !er.requireEnchanted)) },
                                modifier = Modifier.weight(1f)
                            )
                        }
                    }
                }
            }
        }
        Spacer(Modifier.height(6.dp))
    }
}

@Composable
private fun PadMatrixHdr(text: String, modifier: Modifier) {
    Text(
        text = text,
        fontSize = 10.5.sp,
        fontWeight = FontWeight.SemiBold,
        color = MaterialTheme.colorScheme.onSurfaceVariant,
        textAlign = TextAlign.Center,
        modifier = modifier
    )
}
