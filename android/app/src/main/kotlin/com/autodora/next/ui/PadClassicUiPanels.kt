package com.autodora.next.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.autodora.next.R
import com.autodora.next.data.AppSettings
import com.autodora.next.data.TeamPresetRecord
import com.autodora.next.data.TeamPresetRepository
import com.autodora.next.model.*
import com.autodora.next.overlay.PathOverlayView

private val PadCAccentIndigo = Color(0xFF3F51B5)
private val PadCAccentTeal = Color(0xFF00897B)
private val PadCAccentAmber = Color(0xFFEF6C00)
private val PadCAccentBlue = Color(0xFF1E88E5)
private val PadCAccentPurple = Color(0xFF7B1FA2)

/**
 * Classic Puzzle & Dragons (パズル＆ドラゴンズ / 智龙迷城) Native Strategy Tab —
 * 100% compact Material You drawer & visual parity with TOS and P&D 0
 * (reusing ColoredCollapsibleDrawerCard, CompactChoicePill, CompactSwitchLine, zero ellipsis, and (?) help).
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun PadClassicStrategyTab(
    settings: AppSettings,
    presets: List<TeamPresetRecord>,
    onUpdateSettings: ((AppSettings) -> AppSettings) -> Unit,
    onSavePreset: (TeamBasePreset, Boolean) -> Unit,
    onResetStrategy: () -> Unit,
    onShowHelp: (String, String) -> Unit
) {
    val ctx = LocalContext.current
    val classicPresets = remember(presets) {
        val list = presets.filter { it.preset.gameProfile == GameProfile.PAD_CLASSIC }
        if (list.isNotEmpty()) list else TeamPresetRepository.defaultBuiltInPresetsForGame(GameProfile.PAD_CLASSIC)
            .map { TeamPresetRecord(it, isBuiltIn = true, updatedAtMs = 0L) }
    }
    val activeRecord = classicPresets.firstOrNull { it.preset.id == settings.padClassicActivePresetId }
        ?: classicPresets.first()
    val preset = activeRecord.preset
    val cfg = preset.baseConfig

    fun updateCfg(transform: (RuleConfig) -> RuleConfig) {
        onSavePreset(preset.copy(baseConfig = transform(cfg).copy(padClassicMode = true, pad0Mode = false)), activeRecord.isBuiltIn)
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 10.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        // Preset Selector & Board Spec Card
        ColoredCollapsibleDrawerCard(
            title = "${stringResource(R.string.game_profile_pad_classic)} · ${preset.name}",
            accentColor = PadCAccentPurple,
            summaryText = when (settings.padClassicBoardSpec) {
                Pad0BoardSpec.AUTO -> stringResource(R.string.pad0_spec_auto)
                Pad0BoardSpec.GRID_6X5 -> stringResource(R.string.pad0_spec_6x5)
                Pad0BoardSpec.GRID_7X6 -> stringResource(R.string.pad0_spec_7x6)
                Pad0BoardSpec.GRID_5X4 -> stringResource(R.string.pad0_spec_5x4)
            },
            highlighted = true,
            initialExpanded = true,
            onHelp = {
                onShowHelp(
                    ctx.getString(R.string.help_pad_classic_awakening_title),
                    ctx.getString(R.string.help_pad_classic_awakening_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    classicPresets.forEach { rec ->
                        CompactChoicePill(
                            label = rec.preset.name,
                            selected = rec.preset.id == preset.id,
                            onClick = {
                                onUpdateSettings { it.copy(padClassicActivePresetId = rec.preset.id) }
                            }
                        )
                    }
                    CompactChoicePill(
                        label = stringResource(R.string.btn_reset_strategy),
                        selected = false,
                        onClick = onResetStrategy
                    )
                }
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    Text(
                        text = stringResource(R.string.pad0_board_spec_label),
                        fontSize = 11.5.sp,
                        fontWeight = FontWeight.Medium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                    listOf(
                        Pad0BoardSpec.AUTO to R.string.pad0_spec_auto,
                        Pad0BoardSpec.GRID_6X5 to R.string.pad0_spec_6x5,
                        Pad0BoardSpec.GRID_7X6 to R.string.pad0_spec_7x6,
                        Pad0BoardSpec.GRID_5X4 to R.string.pad0_spec_5x4
                    ).forEach { (spec, resId) ->
                        CompactChoicePill(
                            label = stringResource(resId),
                            selected = settings.padClassicBoardSpec == spec,
                            onClick = { onUpdateSettings { it.copy(padClassicBoardSpec = spec) } },
                            modifier = Modifier.weight(1f)
                        )
                    }
                }
            }
        }

        // Card 1 (Indigo): 目标、连击与经典 P&D 觉醒火力倾向
        val goalGroup = cfg.goalMode.normalizedGroup()
        val card1Summary = buildList {
            add(LocaleHelper.goalSummary(ctx, cfg))
            add(LocaleHelper.padClassicDamageStyleLabel(ctx, cfg.padClassicDamageStyle))
            if (cfg.minTotalCombo > 0) add("≥${cfg.minTotalCombo}C")
            if (cfg.exactTotalCombo >= 0) add("=${cfg.exactTotalCombo}C")
        }.joinToString(" · ")
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.unified_group_goal_combo),
            accentColor = PadCAccentIndigo,
            summaryText = card1Summary,
            highlighted = true,
            initialExpanded = true,
            onHelp = {
                onShowHelp(
                    ctx.getString(R.string.help_pad_classic_goal_title),
                    ctx.getString(R.string.help_pad_classic_goal_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    CompactChoicePill(
                        label = stringResource(R.string.goal_high_combo),
                        selected = goalGroup == StrategyGoalMode.HIGH_COMBO,
                        onClick = { updateCfg { it.copy(goalMode = StrategyGoalMode.HIGH_COMBO, minDistinctElements = 0) } }
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.goal_group_n_balance),
                        selected = goalGroup == StrategyGoalMode.N_COLOR_BALANCE,
                        onClick = { updateCfg { it.copy(goalMode = StrategyGoalMode.N_COLOR_BALANCE, goalParamN = it.goalParamN.coerceIn(3, 5), minDistinctElements = it.goalParamN.coerceIn(3, 5)) } }
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.goal_group_single_x),
                        selected = goalGroup == StrategyGoalMode.SINGLE_COLOR_X_ORBS,
                        onClick = { updateCfg { it.copy(goalMode = StrategyGoalMode.SINGLE_COLOR_X_ORBS, goalParamX = it.goalParamX.coerceIn(4, 9)) } }
                    )
                }
                if (goalGroup == StrategyGoalMode.N_COLOR_BALANCE) {
                    Row(horizontalArrangement = Arrangement.spacedBy(5.dp), modifier = Modifier.fillMaxWidth()) {
                        listOf(3, 4, 5, 6).forEach { n ->
                            CompactChoicePill(
                                label = "${n}色",
                                selected = cfg.goalParamN == n,
                                onClick = { updateCfg { it.copy(goalParamN = n, minDistinctElements = n) } },
                                modifier = Modifier.weight(1f)
                            )
                        }
                    }
                }
                if (goalGroup == StrategyGoalMode.SINGLE_COLOR_X_ORBS) {
                    Row(horizontalArrangement = Arrangement.spacedBy(5.dp), modifier = Modifier.fillMaxWidth()) {
                        listOf(4, 5, 6, 8, 9).forEach { x ->
                            CompactChoicePill(
                                label = stringResource(R.string.goal_unit_orbs, x),
                                selected = cfg.goalParamX == x,
                                onClick = { updateCfg { it.copy(goalMode = StrategyGoalMode.SINGLE_COLOR_X_ORBS, goalParamX = x) } },
                                modifier = Modifier.weight(1f)
                            )
                        }
                    }
                    FlowRow(
                        horizontalArrangement = Arrangement.spacedBy(5.dp),
                        verticalArrangement = Arrangement.spacedBy(5.dp)
                    ) {
                        CompactChoicePill(
                            label = stringResource(R.string.puzzle_elem_any),
                            selected = cfg.goalTargetElement !in 0..5,
                            onClick = { updateCfg { it.copy(goalTargetElement = -1) } }
                        )
                        for (e in 0..5) {
                            CompactChoicePill(
                                label = LocaleHelper.elementLabel(ctx, e),
                                selected = cfg.goalTargetElement == e,
                                onClick = { updateCfg { it.copy(goalTargetElement = e) } }
                            )
                        }
                    }
                }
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
                            onClick = { updateCfg { it.copy(minTotalCombo = c, exactTotalCombo = -1) } }
                        )
                    }
                    CompactChoicePill(
                        label = stringResource(R.string.combo_type_zero),
                        selected = cfg.exactTotalCombo == 0,
                        onClick = { updateCfg { it.copy(exactTotalCombo = if (it.exactTotalCombo == 0) -1 else 0, minTotalCombo = 0) } }
                    )
                }
                HorizontalDivider(thickness = 0.6.dp, color = MaterialTheme.colorScheme.outlineVariant)
                Text(
                    text = stringResource(R.string.pad_classic_damage_style_label),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.Medium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    PadClassicDamageStyle.entries.forEach { style ->
                        CompactChoicePill(
                            label = LocaleHelper.padClassicDamageStyleLabel(ctx, style),
                            selected = cfg.padClassicDamageStyle == style,
                            onClick = { updateCfg { it.copy(padClassicDamageStyle = style) } }
                        )
                    }
                }
            }
        }

        // Card 2 (Teal): 经典觉醒形态与单色矩阵
        val classicShapes = listOf(
            TargetShape.ANY, TargetShape.SPLIT_3, TargetShape.COUNT_4, TargetShape.COUNT_5,
            TargetShape.ROW, TargetShape.L_SHAPE, TargetShape.T_SHAPE, TargetShape.CROSS,
            TargetShape.SQUARE_3X3, TargetShape.CONNECT_10, TargetShape.CONNECT_12
        )
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.pad0_sec_awakening),
            accentColor = PadCAccentTeal,
            summaryText = buildList {
                if (cfg.shapeShield.requireSquare3x3Count > 0) add("3×3")
                if (cfg.padClassicRequireHeartL) add(stringResource(R.string.pad_classic_sw_heart_l))
                if (cfg.pad0RequireHeartColumnFua) add("FUA")
                if (cfg.pad0RequireHeart3x3Sfua) add("SFUA")
                if (cfg.shapeShield.requireTCount > 0) add("T字")
                if (cfg.shapeShield.requireLCount > 0) add("L字")
                if (cfg.crossShield.requiredCount > 0) add("十字")
            }.joinToString(" · ").ifEmpty { stringResource(R.string.ov_card_none_set) },
            highlighted = cfg.shapeShield.requireSquare3x3Count > 0 || cfg.padClassicRequireHeartL || cfg.pad0RequireHeartColumnFua || cfg.pad0RequireHeart3x3Sfua,
            initialExpanded = true,
            onHelp = {
                onShowHelp(
                    ctx.getString(R.string.help_pad_classic_awakening_title),
                    ctx.getString(R.string.help_pad_classic_awakening_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                FlowRow(
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalArrangement = Arrangement.spacedBy(5.dp)
                ) {
                    CompactChoicePill(
                        label = stringResource(R.string.shape_sq3x3),
                        selected = cfg.shapeShield.requireSquare3x3Count > 0,
                        onClick = { updateCfg { it.copy(shapeShield = it.shapeShield.copy(requireSquare3x3Count = if (it.shapeShield.requireSquare3x3Count > 0) 0 else 1)) } }
                    )
                    CompactChoicePill(
                        label = stringResource(R.string.pad_classic_sw_heart_l),
                        selected = cfg.padClassicRequireHeartL,
                        onClick = { updateCfg { it.copy(padClassicRequireHeartL = !it.padClassicRequireHeartL) } }
                    )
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
                    CompactChoicePill(
                        label = stringResource(R.string.shape_t),
                        selected = cfg.shapeShield.requireTCount > 0,
                        onClick = { updateCfg { it.copy(shapeShield = it.shapeShield.copy(requireTCount = if (it.shapeShield.requireTCount > 0) 0 else 1)) } }
                    )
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
                CompactSwitchLine(
                    title = stringResource(R.string.pad0_sw_l_unlock),
                    checked = cfg.pad0PreferLUnlock,
                    onCheckedChange = { v -> updateCfg { it.copy(pad0PreferLUnlock = v) } }
                )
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
                HorizontalDivider(thickness = 0.6.dp, color = MaterialTheme.colorScheme.outlineVariant)
                for (e in 0..5) {
                    val er = cfg.elementRules.getOrElse(e) { ElementRule() }
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(5.dp)
                    ) {
                        Box(
                            modifier = Modifier
                                .size(width = 28.dp, height = 24.dp)
                                .clip(RoundedCornerShape(6.dp))
                                .background(Color(PathOverlayView.elementColor(Element.fromCode(e)))),
                            contentAlignment = Alignment.Center
                        ) {
                            Text(
                                text = LocaleHelper.elementLabel(ctx, e),
                                color = Color.White,
                                fontSize = 11.sp,
                                fontWeight = FontWeight.Bold
                            )
                        }
                        CompactChoicePill(
                            label = LocaleHelper.targetShapeLabel(ctx, er.targetShape),
                            selected = er.targetShape != TargetShape.ANY,
                            onClick = {
                                val nextShape = classicShapes[(classicShapes.indexOf(er.targetShape) + 1) % classicShapes.size]
                                updateCfg { prev ->
                                    val list = prev.elementRules.toMutableList()
                                    list[e] = list[e].copy(targetShape = nextShape)
                                    prev.copy(elementRules = list)
                                }
                            },
                            modifier = Modifier.weight(1.2f)
                        )
                        CompactChoicePill(
                            label = LocaleHelper.elementPriorityLabel(ctx, er.priority),
                            selected = er.priority != ElementPriority.NORMAL,
                            onClick = {
                                val nextPrio = when (er.priority) {
                                    ElementPriority.NORMAL -> ElementPriority.HIGH
                                    ElementPriority.HIGH -> ElementPriority.RESERVE
                                    else -> ElementPriority.NORMAL
                                }
                                updateCfg { prev ->
                                    val list = prev.elementRules.toMutableList()
                                    list[e] = list[e].copy(priority = nextPrio)
                                    prev.copy(elementRules = list)
                                }
                            },
                            modifier = Modifier.weight(0.9f)
                        )
                    }
                }
            }
        }

        // Card 3 (Amber): 特殊珠、机关与转盘
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.pad0_sec_hazards),
            accentColor = PadCAccentAmber,
            summaryText = buildList {
                if (cfg.pad0BlindBoardMode != Pad0BlindBoardMode.OFF) {
                    add(LocaleHelper.pad0BlindBoardModeLabel(ctx, cfg.pad0BlindBoardMode))
                }
                if (cfg.pad0MustClearBombs) add(stringResource(R.string.pad0_orb_bomb))
                if (cfg.pad0AvoidPoison) add(stringResource(R.string.pad0_sw_avoid_poison))
                if (cfg.pad0RouletteExtractEnabled) add(stringResource(R.string.pad0_brush_roulette))
            }.joinToString(" · "),
            highlighted = cfg.pad0MustClearBombs || cfg.pad0RouletteExtractEnabled || cfg.pad0BlindBoardMode != Pad0BlindBoardMode.OFF,
            initialExpanded = true,
            onHelp = {
                onShowHelp(
                    ctx.getString(R.string.help_pad_classic_hazards_title),
                    ctx.getString(R.string.help_pad_classic_hazards_body)
                )
            }
        ) {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(
                    text = stringResource(R.string.pad0_blind_mode_label),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.Medium,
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
                HorizontalDivider(thickness = 0.6.dp, color = MaterialTheme.colorScheme.outlineVariant)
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
                HorizontalDivider(thickness = 0.6.dp, color = MaterialTheme.colorScheme.outlineVariant)
                Text(
                    text = stringResource(R.string.pad0_unmatchable_label),
                    fontSize = 11.5.sp,
                    fontWeight = FontWeight.Medium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
                )
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(4.dp)
                ) {
                    for (e in 0..5) {
                        val bit = 1 shl e
                        val selected = (cfg.unmatchableElementsMask and bit) != 0
                        CompactChoicePill(
                            label = LocaleHelper.elementLabel(ctx, e),
                            selected = selected,
                            onClick = { updateCfg { it.copy(unmatchableElementsMask = it.unmatchableElementsMask xor bit) } },
                            modifier = Modifier.weight(1f)
                        )
                    }
                }
                HorizontalDivider(thickness = 0.6.dp, color = MaterialTheme.colorScheme.outlineVariant)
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
                                label = "${cnt}颗",
                                selected = cfg.pad0MaxRouletteExtracts == cnt,
                                onClick = { updateCfg { it.copy(pad0MaxRouletteExtracts = cnt) } }
                            )
                        }
                    }
                }
            }
        }

        // Card 4 (Blue): 步数、斜转与算力
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.ov_card_budget_start),
            accentColor = PadCAccentBlue,
            summaryText = "${if (cfg.useSystemSteps) settings.padClassicMaxSteps else cfg.maxSteps}步 · 算力${if (cfg.useSystemBeam) settings.beamWidth else cfg.beamWidth}",
            highlighted = false,
            initialExpanded = false,
            onHelp = {
                onShowHelp(
                    ctx.getString(R.string.ov_card_budget_start),
                    ctx.getString(R.string.help_budget_start_full_body)
                )
            }
        ) {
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
        }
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
            .padding(horizontal = 10.dp, vertical = 8.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp)
    ) {
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.pad0_sec_skill_global),
            accentColor = PadCAccentPurple,
            summaryText = if (skCfg.autoCastEnabled) "$enabledSlotsCount/6 开启" else stringResource(R.string.ov_card_none_set),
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
                Text(
                    text = stringResource(R.string.pad_classic_sw_auto_skill_sub),
                    fontSize = 10.5.sp,
                    lineHeight = 14.sp,
                    color = MaterialTheme.colorScheme.onSurfaceVariant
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
            }
        }

        // Card 2 (Indigo): 1-6 号位技能触发规则 (队长 + 4 队员 + 好友)
        ColoredCollapsibleDrawerCard(
            title = stringResource(R.string.pad_classic_sec_skill_slots),
            accentColor = PadCAccentIndigo,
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
                                    label = if (slot.enabled) "已启用" else "已关闭",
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
    }
}
